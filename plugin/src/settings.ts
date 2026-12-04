// Settings tab: the OCR engine of "Add OCR text layer" and the installation
// check of reprocess-raw. Desktop only; mobile shows why.

import { App, DropdownComponent, Platform, PluginSettingTab, Setting, SettingGroup } from "obsidian";
import { INSTALL_DOCS_URL, findCli } from "./conversion-controller.ts";
import { checkEngineHere } from "./conversion-host.ts";
import type OcrTextLayerPlugin from "./main.ts";
import {
	DEFAULT_OCR_SETTINGS,
	DESKTOP_ONLY_MESSAGE,
	OCR_ENGINES,
	isOcrEngine,
	type OcrEngine,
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
