# Homebrew dependencies of obsidian-ocr-pipeline (Stage 1)
# Installed by setup.sh via: brew bundle --file=Brewfile
#
# Deliberately NOT included:
#  - ocrmypdf: the brew build has the pyexpat bug on macOS; setup.sh installs
#    it into a venv instead (~/.venvs/ocrmypdf, requirements/ocrmypdf.lock)
#  - node: the plugin installs without a build (main.js is committed)
#  - python@3.12: brew bottles link against a newer libexpat than macOS ships
#    (pyexpat: Symbol not found). setup.sh uses uv instead
#    (python-build-standalone, bundles expat).

brew "qpdf"
brew "ghostscript"
brew "img2pdf"
brew "tesseract-lang"
brew "poppler"          # pdfinfo, pdftotext
brew "pngquant"
brew "jbig2enc"         # provides the jbig2 command
brew "unpaper"
brew "uv"               # managed Python 3.12 (standalone build)
