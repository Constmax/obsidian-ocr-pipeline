// Plugin entry point: the "Add OCR text layer" and "Add OCR text layer to a
// copy" commands, their PDF file-menu entries, the progress status-bar item
// and the settings tab. The run itself is delegated to the
// OcrRunController.

import { App, Menu, Plugin, SuggestModal, TAbstractFile, TFile } from "obsidian";

import { Settings, SettingsTab, DEFAULT_SETTINGS } from "./settings.ts";
import { parseOcrSettings } from "./ocr-settings.ts";
import { OcrRunController } from "./ocr-run.ts";
import { createOcrRunHost, createTextLayerHost } from "./obsidian-host.ts";
import { runAddTextLayer, type TextLayerHost, type TextLayerTarget } from "./text-layer.ts";

export default class OcrTextLayerPlugin extends Plugin {
	settings: Settings = { ...DEFAULT_SETTINGS };
	ocr!: OcrRunController;
	private textLayerHost!: TextLayerHost;

	async onload(): Promise<void> {
		const progressStatus = this.addStatusBarItem();
		progressStatus.addClass("mod-clickable");
		progressStatus.setAttribute("aria-label", "Show OCR progress");
		progressStatus.hide();
		this.ocr = new OcrRunController(createOcrRunHost(this.app, progressStatus));
		this.textLayerHost = createTextLayerHost(this.app, () => this.settings);
		await this.loadSettings();

		this.addCommand({
			id: "add-text-layer",
			name: "Add text layer to PDF",
			callback: () => this.selectPdfForTextLayer("original"),
		});

		this.addCommand({
			id: "add-text-layer-to-copy",
			name: "Add text layer to a copy of a PDF",
			callback: () => this.selectPdfForTextLayer("copy"),
		});

		this.registerEvent(
			this.app.workspace.on("file-menu", (menu, file) => {
				this.populateFileMenu(menu, file);
			}),
		);

		this.addSettingTab(new SettingsTab(this.app, this));
	}

	onunload(): void {
		this.ocr?.dispose();
	}

	async loadSettings(): Promise<void> {
		// Invalid values (e.g. an engine this version does not offer) fall back
		// to the defaults field by field.
		this.settings = { ...DEFAULT_SETTINGS, ...parseOcrSettings(await this.loadData()) };
	}

	async saveSettings(): Promise<void> {
		await this.saveData(this.settings);
	}

	/** Adds the text layer to this PDF itself, or to a new copy of it. */
	addTextLayer(file: TFile, target: TextLayerTarget = "original"): void {
		void runAddTextLayer(
			{ path: file.path, basename: file.basename },
			this.ocr,
			this.textLayerHost,
			target,
		);
	}

	private selectPdfForTextLayer(target: TextLayerTarget): void {
		if (!this.ocr.ensureIdle()) return;
		// `reprocess-raw` takes PDF input only (Issue #100).
		const modal = new PdfSelectModal(
			this.app,
			this.app.vault.getFiles().filter((f) => f.extension === "pdf"),
		);
		modal.setPlaceholder(
			target === "copy" ? "Search PDF for an OCR copy…" : "Search PDF for an OCR text layer…",
		);
		modal.onSelection = (file) => this.addTextLayer(file, target);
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
		menu.addItem((i) =>
			i
				.setTitle("Add OCR text layer to a copy")
				.setIcon("copy-plus")
				.onClick(() => this.addTextLayer(file, "copy")),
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
