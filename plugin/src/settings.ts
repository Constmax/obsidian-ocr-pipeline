// Settings tab: the OCR engine of "Add OCR text layer", where its copy goes,
// and the installation check of reprocess-raw. Desktop only; mobile shows why.

import {
	AbstractInputSuggest,
	App,
	DropdownComponent,
	Platform,
	PluginSettingTab,
	Setting,
	SettingGroup,
} from "obsidian";
import { INSTALL_DOCS_URL, findCli } from "./ocr-run.ts";
import { checkEngineHere } from "./obsidian-host.ts";
import type OcrTextLayerPlugin from "./main.ts";
import {
	DEFAULT_OCR_SETTINGS,
	DESKTOP_ONLY_MESSAGE,
	OCR_ENGINES,
	SAVE_RESULTS,
	isOcrEngine,
	isSaveResult,
	normalizeCopyFolder,
	suggestCopyFolders,
	type OcrEngine,
	type SaveResult,
	saveResultOf,
	withSaveResult,
	type OcrSettings,
} from "./ocr-settings.ts";

export type Settings = OcrSettings;

export const DEFAULT_SETTINGS: Settings = { ...DEFAULT_OCR_SETTINGS };

/** One label per offered engine; the Record type rejects extra engines. */
const ENGINE_LABELS: Record<OcrEngine, string> = {
	auto: "Automatic",
	apple: "Apple Vision",
	tesseract: "Tesseract",
	paddle: "Apple Vision + RapidOCR (Paddle fast)",
};

/** One label per Save result choice; the Record type rejects extra choices. */
export const SAVE_RESULT_LABELS: Record<SaveResult, string> = {
	replace: "Replace the original",
	beside: "Copy next to the original",
	folder: "Copy into the copy folder",
};

/** Suggests the vault's folders under the copy folder field as the user types. */
class FolderSuggest extends AbstractInputSuggest<string> {
	constructor(
		app: App,
		private folderInputEl: HTMLInputElement,
	) {
		super(app, folderInputEl);
	}

	protected getSuggestions(query: string): string[] {
		const folders = this.app.vault.getAllFolders(false).map((folder) => folder.path);
		return suggestCopyFolders(folders, query);
	}

	renderSuggestion(folder: string, el: HTMLElement): void {
		el.setText(folder);
	}

	selectSuggestion(folder: string): void {
		this.setValue(folder);
		// The text field saves on "input", as if the user had typed the path.
		this.folderInputEl.dispatchEvent(new Event("input"));
		this.close();
	}
}

export class SettingsTab extends PluginSettingTab {
	constructor(
		app: App,
		private plugin: OcrTextLayerPlugin,
	) {
		super(app, plugin);
	}

	display(): void {
		const { containerEl } = this;
		containerEl.empty();
		if (!Platform.isDesktopApp) {
			this.hint(DESKTOP_ONLY_MESSAGE);
			return;
		}
		this.engineSettings();
		this.installationSettings();
	}

	/** Muted note above or below a group. */
	private hint(text: string): void {
		this.containerEl.createEl("p", { cls: "ocr-settings-note", text });
	}

	private engineSettings(): void {
		const group = new SettingGroup(this.containerEl).setHeading("OCR text layer");

		group.addSetting((engineSetting) => {
			engineSetting
				.setName("OCR engine")
				.setDesc(
					"Used for new OCR text layers. Automatic uses Apple Vision + RapidOCR " +
						"(Paddle fast) when it is ready, otherwise Apple Vision when its OCRmyPDF " +
						"plugin is installed, and Tesseract after that. Apple Vision + " +
						"RapidOCR (Paddle fast) reads with Apple Vision, re-reads citations with " +
						"RapidOCR, and keeps two-column pages in reading order; it is " +
						"offered once the installation check passes.",
				)
				.addDropdown((d) => {
					const stored = this.plugin.settings.ocrEngine;
					for (const engine of OCR_ENGINES) {
						// PaddleOCR joins after the check below, unless it is the stored value.
						if (engine !== "paddle" || stored === "paddle") {
							d.addOption(engine, ENGINE_LABELS[engine]);
						}
					}
					d.setValue(stored).onChange(async (value) => {
						if (!isOcrEngine(value)) return;
						this.plugin.settings.ocrEngine = value;
						await this.plugin.saveSettings();
					});
					void this.offerPaddle(d, engineSetting);
				});
		});

		group.addSetting((setting) => {
			setting
				.setName("Scan as pattern for PdfCraft")
				.setDesc(
					"PdfCraft selects the whole page when you click beside the text of a scan. " +
						"On: new text layers repaint the scan as a pattern fill, which looks the " +
						"same but is no longer an image, so PdfCraft selects only text. Other apps " +
						"then cannot export or compress the scan as an image.",
				)
				.addToggle((t) =>
					t.setValue(this.plugin.settings.scanAsPattern).onChange(async (value) => {
						this.plugin.settings.scanAsPattern = value;
						await this.plugin.saveSettings();
					}),
				);
		});

		group.addSetting((setting) => {
			setting
				.setName("Save result")
				.setDesc(
					"Replace the original keeps the PDF's path and links; the old file goes to " +
						"the trash. The copy choices leave the original unchanged and save " +
						"<name>-ocr.pdf; an existing file is never overwritten. The ribbon button " +
						"and the toggle command switch between replacing and the last copy choice.",
				)
				.addDropdown((d) => {
					for (const result of SAVE_RESULTS) d.addOption(result, SAVE_RESULT_LABELS[result]);
					d.setValue(saveResultOf(this.plugin.settings)).onChange(async (value) => {
						if (!isSaveResult(value)) return;
						this.plugin.settings = withSaveResult(this.plugin.settings, value);
						await this.plugin.saveSettings();
						// Shows or hides the copy folder setting.
						this.display();
					});
				});
		});

		if (saveResultOf(this.plugin.settings) !== "folder") return;
		group.addSetting((setting) => {
			setting
				.setName("Copy folder")
				.setDesc(
					"Vault folder for the copies. Type to pick an existing folder; a new one is " +
						"created on the first run.",
				)
				.addText((t) => {
					new FolderSuggest(this.app, t.inputEl);
					t.setPlaceholder(DEFAULT_SETTINGS.copyFolder)
						.setValue(this.plugin.settings.copyFolder)
						.onChange(async (value) => {
							// An empty or invalid path keeps the last valid folder; the field says so.
							const folder = normalizeCopyFolder(value);
							t.inputEl.toggleClass("ocr-invalid-input", folder === null);
							t.inputEl.title =
								folder === null
									? `Not saved: use a vault path without "..", backslashes or hidden folders. Still using "${this.plugin.settings.copyFolder}".`
									: "";
							if (folder === null) return;
							this.plugin.settings.copyFolder = folder;
							await this.plugin.saveSettings();
						});
				});
		});
	}

	/**
	 * Adds PaddleOCR to the engine list once `reprocess-raw --check-engine`
	 * finds it usable; otherwise names the reason under the setting.
	 */
	private async offerPaddle(dropdown: DropdownComponent, setting: Setting): Promise<void> {
		const problem = await checkEngineHere(this.app, "paddle");
		if (problem === null) {
			if (!dropdown.selectEl.querySelector('option[value="paddle"]')) {
				dropdown.addOption("paddle", ENGINE_LABELS.paddle);
			}
			return;
		}
		const reason = problem.replace(/\.$/, "");
		const text =
			this.plugin.settings.ocrEngine === "paddle"
				? `${ENGINE_LABELS.paddle} is not usable here: ${reason}. OCR text layers use Automatic until it is.`
				: `${ENGINE_LABELS.paddle} is not offered: ${reason}.`;
		setting.descEl.createDiv({ cls: "ocr-settings-hint", text });
	}

	/** Where reprocess-raw was found, and `--check-engine` for the chosen engine. */
	private installationSettings(): void {
		const group = new SettingGroup(this.containerEl).setHeading("Installation");

		group.addSetting((setting) => {
			const found = findCli("reprocess-raw");
			setting
				.setName("Check installation")
				.setDesc(
					found === null
						? "reprocess-raw was not found in ~/bin, /usr/local/bin or PATH, where setup.sh installs it."
						: `Runs reprocess-raw --check-engine for the chosen engine. Found: ${found}`,
				);
			const output = setting.descEl.createEl("pre", { cls: "ocr-installation-check" });
			output.hide();
			const docs = setting.descEl.createEl("a", {
				text: "How to install or repair: docs/installation.md",
				href: INSTALL_DOCS_URL,
			});
			docs.toggle(found === null);
			setting.addButton((b) =>
				b.setButtonText("Check").onClick(async () => {
					b.setDisabled(true).setButtonText("Checking…");
					output.setText("");
					output.show();
					docs.hide();
					try {
						const engine = this.plugin.settings.ocrEngine;
						const problem = await checkEngineHere(this.app, engine);
						output.setText(
							[
								`${ENGINE_LABELS[engine]}: ${problem === null ? "ready" : "not ready"}`,
								...(problem === null ? [] : [problem]),
							].join("\n"),
						);
						docs.toggle(problem !== null);
					} finally {
						b.setDisabled(false).setButtonText("Check");
					}
				}),
			);
		});
	}
}
