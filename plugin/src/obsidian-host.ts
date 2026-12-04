// Obsidian side of the OcrRunController and the "Add OCR text layer" action:
// Notices, the progress status-bar item, vault paths, the copy folder and the trash.

import { FileSystemAdapter, Notice, Platform, normalizePath, type App } from "obsidian";

import { homedir } from "os";

import { resolveCli, type OcrRunHost } from "./ocr-run.ts";
import { checkEngine, cliVersion, type CliVersion } from "./cli.ts";
import { ExemptionModal } from "./exemption-modal.ts";
import type { TextLayerHost } from "./text-layer.ts";
import { ProgressPresenter, type ProgressNotice, type ProgressSurfaces } from "./progress-display.ts";
import type { OcrEngine } from "./ocr-settings.ts";
import type { Settings } from "./settings.ts";

/**
 * `reprocess-raw --check-engine` for this machine, run from the vault folder
 * like the OCR text layer: null when `engine` is usable, otherwise the reason.
 */
export function checkEngineHere(app: App, engine: OcrEngine): Promise<string | null> {
	const adapter = app.vault.adapter;
	const cwd = adapter instanceof FileSystemAdapter ? adapter.getBasePath() : homedir();
	return checkEngine(engine, resolveCli("reprocess-raw"), cwd);
}

/** `reprocess-raw --version` for this machine, run from the vault folder (#225). */
export function cliVersionHere(app: App): Promise<CliVersion> {
	const adapter = app.vault.adapter;
	const cwd = adapter instanceof FileSystemAdapter ? adapter.getBasePath() : homedir();
	return cliVersion(resolveCli("reprocess-raw"), cwd);
}

/** A Notice whose URLs are links, e.g. the installation docs in a failure. */
export function noticeWithLinks(message: string, durationMs?: number): void {
	const fragment = createFragment();
	let last = 0;
	for (const match of message.matchAll(/https:\/\/[^\s)]*[^\s).,]/g)) {
		fragment.appendText(message.slice(last, match.index));
		fragment.createEl("a", { text: match[0], href: match[0] });
		last = match.index + match[0].length;
	}
	fragment.appendText(message.slice(last));
	new Notice(fragment, durationMs);
}

/** Hidden vault folder where `--keep-original` leaves a replaced PDF until it is trashed. */
const ORIGINALS_FOLDER = ".ocr-originals";

export function createTextLayerHost(app: App, settings: () => Settings): TextLayerHost {
	return {
		isDesktop: Platform.isDesktopApp,
		notify: noticeWithLinks,
		settings: () => settings(),
		checkEngine: (engine) => checkEngineHere(app, engine),
		async originalSlot(fileName) {
			// One folder per run keeps the file name, which the trash shows.
			const folder = normalizePath(`${ORIGINALS_FOLDER}/${Date.now()}`);
			try {
				if (await app.vault.adapter.exists(folder)) return null;
				await app.vault.adapter.mkdir(folder);
				return `${folder}/${fileName}`;
			} catch {
				return null;
			}
		},
		async trashOriginal(path) {
			try {
				if (await app.vault.adapter.trashSystem(path)) return true;
				await app.vault.adapter.trashLocal(path);
				return true;
			} catch {
				return false;
			}
		},
		async releaseOriginalSlot(path) {
			const folder = path.slice(0, path.lastIndexOf("/"));
			try {
				const { files, folders } = await app.vault.adapter.list(folder);
				// Only an empty folder: rmdir(folder, false) fails with EISDIR in Obsidian 1.13.
				if (files.length === 0 && folders.length === 0) await app.vault.adapter.rmdir(folder, true);
			} catch {
				// An empty hidden folder left behind is harmless.
			}
		},
		async pathExists(path) {
			return app.vault.adapter.exists(normalizePath(path));
		},
		async ensureFolder(folder) {
			const path = normalizePath(folder);
			try {
				if (await app.vault.adapter.exists(path)) {
					return (await app.vault.adapter.stat(path))?.type === "folder";
				}
				// Creates missing parents too.
				await app.vault.createFolder(path);
				return true;
			} catch {
				return false;
			}
		},
		offerExemptions(offer) {
			// Stays until the user acts on it or clicks it away.
			const notice = new Notice(offer.message, 0);
			const button = notice.containerEl.createEl("button", {
				text: "Run with page exemptions…",
				cls: "ocr-notice-button",
			});
			button.addEventListener("click", () => {
				notice.hide();
				new ExemptionModal(app, offer).open();
			});
		},
	};
}

/** A persistent progress notice with Hide and, unless null, Cancel. */
function openProgressNotice(message: string, onCancel: (() => void) | null): ProgressNotice {
	const notice = new Notice(message, 0);
	let hidden = false;
	const hide = () => {
		hidden = true;
		notice.hide();
	};
	// Obsidian hides a notice the user clicks. Its fade-out keeps it in the
	// DOM for a moment, so the click itself marks it hidden.
	notice.containerEl.addEventListener("click", () => {
		hidden = true;
	});
	const hideBtn = notice.containerEl.createEl("button", {
		text: "Hide",
		cls: "ocr-notice-button",
		attr: { "aria-label": "The run continues; the status bar shows its progress" },
	});
	hideBtn.addEventListener("click", (event) => {
		event.stopPropagation();
		hide();
	});
	if (onCancel !== null) {
		const cancelBtn = notice.containerEl.createEl("button", {
			text: "Cancel",
			cls: "ocr-notice-button",
		});
		cancelBtn.addEventListener("click", (event) => {
			// Keeps the notice open, so it shows the cancelling state.
			event.stopPropagation();
			cancelBtn.detach();
			onCancel();
		});
	}
	return {
		setMessage: (text) => {
			notice.setMessage(text);
		},
		hide,
		isShown: () => !hidden && notice.containerEl.isConnected,
	};
}

/**
 * `progressStatus` is the plugin's status-bar item: it shows the running
 * OCR run and brings its notice back on click.
 */
export function createOcrRunHost(app: App, progressStatus: HTMLElement): OcrRunHost {
	let current: ProgressPresenter | null = null;
	progressStatus.addEventListener("click", () => current?.reopen());
	const surfaces: ProgressSurfaces = {
		openNotice: openProgressNotice,
		statusBar: {
			show(text) {
				// The inner span clips with an ellipsis; the flex item itself cannot.
				progressStatus.empty();
				progressStatus.createSpan({ text, cls: "ocr-progress-status-text" });
				progressStatus.show();
			},
			hide() {
				progressStatus.empty();
				progressStatus.hide();
				// The run is over; a click on the hidden item has nothing to reopen.
				current = null;
			},
		},
	};
	return {
		notify: noticeWithLinks,
		showProgress(message, onCancel) {
			current = new ProgressPresenter(surfaces, message, onCancel);
			return current;
		},
		vaultBasePath() {
			const adapter = app.vault.adapter;
			return adapter instanceof FileSystemAdapter ? adapter.getBasePath() : null;
		},
	};
}
