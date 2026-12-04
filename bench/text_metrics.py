"""Text metrics shared by the Stage-1 benchmark (stage1_bench.py).

Three numbers, because they carry different decisions:

  wortgenauigkeit  multiset match of the words, independent of order: the
                   share a repair pass could address at all.
  reihenfolge      sequence similarity of the same words: drops when columns
                   or reading order go wrong.
  zitattreue       share of the truth's statute citations that come back
                   unchanged.

Moved out of bench_ocr.py when Stage 2 (pdf2md) was archived at the git tag
`pdf2md-archiv`; the keys stay German because recorded results use them.
"""
import difflib
import re
from collections import Counter


# Normzitat: "§ 823 I BGB", "§§ 946, 947 II BGB", "Art. 12 GG". Bewusst grob —
# gemessen wird die Uebereinstimmung, nicht die Grammatik des Zitats.
_NORM = (r"\d+[a-z]?(?:\s*[IVXlivx]+)?"
         r"(?:\s*(?:Abs|S|Satz|Alt|Nr|HS|Hs|Var|lit)\.?\s*\d+[a-z]?)*")
ZITAT = re.compile(r"(?:§{1,2}|Art\.)\s*" + _NORM
                   + r"(?:\s*,\s*" + _NORM + r")*"       # "§§ 946, 947 II BGB"
                   # Gesetzesname nur, wenn er wie einer aussieht: mindestens
                   # zwei Grossbuchstaben (BGB, StGB, VwGO, IFG, SPolG). Sonst
                   # zieht das Muster das naechste beliebige Wort mit hinein
                   # ("§ 12 Eser", "§ 123 I Der") und jede Abweichung dort
                   # zaehlt faelschlich als verlorenes Zitat.
                   + r"(?:\s+(?=[A-ZÄÖÜ\w]*[A-ZÄÖÜ][A-ZÄÖÜ\w]*[A-ZÄÖÜ])"
                     r"[A-ZÄÖÜ][A-Za-zÄÖÜäöü]{1,8})?")


def nur_text(md):
    """Markdown-Auszeichnung heraus, Inhalt behalten."""
    md = re.sub(r"%%.*?%%", " ", md, flags=re.S)          # Seitenmarken
    md = re.sub(r"!\[\[.*?\]\]", " ", md)                 # Bildeinbettungen
    md = re.sub(r"^\s*>\s?", "", md, flags=re.M)          # Callout-Praefix
    md = re.sub(r"^#{1,6}\s*", "", md, flags=re.M)        # Ueberschriftgrade
    md = re.sub(r"\[\^(\d+)\]:?", r" \1 ", md)            # Fussnoten
    md = md.replace("**", " ").replace("|", " ")
    return re.sub(r"\s+", " ", md).strip()


def woerter(s):
    return re.findall(r"[\wÄÖÜäöüß§€%]+", s)


def vergleiche(wahr, ocr):
    w_wahr, w_ocr = woerter(nur_text(wahr)), woerter(nur_text(ocr))
    if not w_wahr:
        return None
    gemeinsam = sum((Counter(w_wahr) & Counter(w_ocr)).values())
    reihenfolge = difflib.SequenceMatcher(None, w_wahr, w_ocr,
                                          autojunk=False).ratio()
    z_wahr = [re.sub(r"\s+", " ", z).strip() for z in ZITAT.findall(nur_text(wahr))]
    z_ocr = Counter(re.sub(r"\s+", " ", z).strip()
                    for z in ZITAT.findall(nur_text(ocr)))
    getroffen = sum((Counter(z_wahr) & z_ocr).values())
    return {
        "woerter": len(w_wahr),
        "wortgenauigkeit": gemeinsam / len(w_wahr),
        "reihenfolge": reihenfolge,
        "zitate": len(z_wahr),
        "zitattreue": getroffen / len(z_wahr) if z_wahr else None,
        "fehlende_zitate": sorted((Counter(z_wahr) - z_ocr).elements()),
    }
