// Plugin entry point: the "Add OCR text layer" command, its PDF file-menu
// entry, the progress status-bar item, the settings tab and the CLI version
// check at startup. The run itself is delegated to the OcrRunController.

import { App, Menu, Platform, Plugin, SuggestModal, TAbstractFile, TFile } from "obsidian";

import { Settings, SettingsTab, DEFAULT_SETTINGS } from "./settings.ts";
import { parseOcrSettings } from "./ocr-settings.ts";
import { OcrRunController } from "./ocr-run.ts";
import { cliVersionHere, createOcrRunHost, createTextLayerHost, noticeWithLinks } from "./obsidian-host.ts";
import { versionProblem } from "./cli.ts";
import { runAddTextLayer, type TextLayerHost } from "./text-layer.ts";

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
			callback: () => this.selectPdfForTextLayer(),
		});

		this.registerEvent(
			this.app.workspace.on("file-menu", (menu, file) => {
				this.populateFileMenu(menu, file);
			}),
		);

		this.addSettingTab(new SettingsTab(this.app, this));

		// Once per session: the CLIs are updated by setup.sh, the plugin may be
		// updated on its own (#225).
		this.app.workspace.onLayoutReady(() => {
			void this.checkCliVersion();
		});
	}

	private async checkCliVersion(): Promise<void> {
		if (!Platform.isDesktopApp) return;
		const problem = versionProblem(this.manifest.version, await cliVersionHere(this.app));
		// Stays until clicked: it comes while the vault is still loading.
		if (problem !== null) noticeWithLinks(problem, 0);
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

	/** Adds the text layer to this PDF itself. */
	addTextLayer(file: TFile): void {
		void runAddTextLayer(
			{ path: file.path, basename: file.basename },
			this.ocr,
			this.textLayerHost,
		);
	}

	private selectPdfForTextLayer(): void {
		if (!this.ocr.ensureIdle()) return;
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
