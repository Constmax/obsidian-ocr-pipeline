// Plugin entry point: the "Add OCR text layer" command, its PDF file-menu
// entry, the progress status-bar item and the settings tab. The run itself is
// delegated to the ConversionController.

import { App, Menu, Plugin, SuggestModal, TAbstractFile, TFile } from "obsidian";

import { Settings, SettingsTab, DEFAULT_SETTINGS } from "./settings.ts";
import { parseOcrSettings } from "./ocr-settings.ts";
import { ConversionController } from "./conversion-controller.ts";
import { createConversionHost, createTextLayerHost } from "./conversion-host.ts";
import { runAddTextLayer, type TextLayerHost } from "./text-layer.ts";

export default class OcrTextLayerPlugin extends Plugin {
	settings: Settings = { ...DEFAULT_SETTINGS };
	conversion!: ConversionController;
	private textLayerHost!: TextLayerHost;

	async onload(): Promise<void> {
		const progressStatus = this.addStatusBarItem();
		progressStatus.addClass("mod-clickable");
		progressStatus.setAttribute("aria-label", "Show OCR progress");
		progressStatus.hide();
		this.conversion = new ConversionController(createConversionHost(this.app, progressStatus));
		this.textLayerHost = createTextLayerHost(this.app, () => this.settings);
		await this.loadSettings();

		this.addCommand({
			id: "add-ocr-text-layer",
			name: "Add OCR text layer",
			callback: () => this.selectPdfForTextLayer(),
		});

		this.registerEvent(
			this.app.workspace.on("file-menu", (menu, file) => {
				this.populateFileMenu(menu, file);
			}),
		);

		this.addSettingTab(new SettingsTab(this.app, this));
	}

	onunload(): void {
		this.conversion?.dispose();
	}

	async loadSettings(): Promise<void> {
		// Invalid values (e.g. an engine this version does not offer) fall back
		// to the defaults field by field.
		this.settings = { ...DEFAULT_SETTINGS, ...parseOcrSettings(await this.loadData()) };
	}

	async saveSettings(): Promise<void> {
		await this.saveData(this.settings);
	}

	/** Adds the text layer to this PDF itself. */
	addTextLayer(file: TFile): void {
		void runAddTextLayer(
			{ path: file.path, basename: file.basename },
			this.conversion,
			this.textLayerHost,
		);
	}

	private selectPdfForTextLayer(): void {
		if (!this.conversion.ensureIdle()) return;
		// `reprocess-raw` takes PDF input only (Issue #100).
		const modal = new PdfSelectModal(
			this.app,
			this.app.vault.getFiles().filter((f) => f.extension === "pdf"),
		);
		modal.setPlaceholder("Search PDF for an OCR text layer…");
		modal.onSelection = (file) => this.addTextLayer(file);
		modal.open();
	}

	private populateFileMenu(menu: Menu, file: TAbstractFile): void {
		if (!(file instanceof TFile) || file.extension !== "pdf") return;
		menu.addItem((i) =>
			i
				.setTitle("Add OCR text layer")
				.setIcon("scan-text")
				.onClick(() => this.addTextLayer(file)),
		);
	}
}

class PdfSelectModal extends SuggestModal<TFile> {
	onSelection: ((file: TFile) => void) | null = null;

	constructor(
		app: App,
		private pdfs: TFile[],
	) {
		super(app);
		this.emptyStateText = "No PDFs in vault.";
	}

	getSuggestions(query: string): TFile[] {
		const q = query.trim().toLowerCase();
		if (q.length === 0) return this.pdfs.slice(0, 50);
		return this.pdfs.filter((f) => f.path.toLowerCase().includes(q)).slice(0, 50);
	}

	renderSuggestion(file: TFile, el: HTMLElement): void {
		el.createDiv({ text: file.basename });
		el.createDiv({ cls: "suggestion-note", text: file.path });
	}

	onChooseSuggestion(file: TFile): void {
		this.onSelection?.(file);
	}
}
