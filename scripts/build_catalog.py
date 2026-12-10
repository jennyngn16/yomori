#!/usr/bin/env python3
"""Build a library catalog from complete chapter/dictionary pairs."""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORIES = ROOT / "data" / "stories"
OUT = ROOT / "data" / "catalog.json"
LEVELS = {"en": {"A1","A2","A1-A2","B1","B2","C1","C2"}, "ja": {"N5","N4","N3","N2","N1","N4-N3","N3-N2","N2-N1"}}
SAFE = re.compile(r"^[a-zA-Z0-9_-]+$")
CHAPTER = re.compile(r"^ch(\d+)\.json$")
GROUPS = ("vocabulary","grammar","words","phrases","vocabulary_entries","grammar_entries")
def read(p):
    with p.open(encoding="utf-8-sig") as f:
        return json.load(f)
def rel(p):
    return p.relative_to(ROOT).as_posix()
def localized(value, lang):
    if isinstance(value, dict):
        return value.get(lang) or value.get("vi") or value.get("en") or value.get("ja")
    return value
def entries(d):
    out = {}
    if not isinstance(d, dict): return out
    src = d.get("entries") or d.get("dictionary") or d
    if isinstance(src, list):
        for e in src:
            if isinstance(e, dict) and (e.get("id") or e.get("entry_id")):
                out[e.get("id") or e["entry_id"]] = e
    elif isinstance(src, dict):
        for k,e in src.items():
            if isinstance(e, dict) and any(e.get(x) for x in ("lemma","meaning_vi","meaning","pattern","headword","definition_vi","explanation_vi")):
                out[k] = e
    for k in GROUPS:
        if isinstance(d.get(k), (dict,list)) and d[k] is not src:
            out.update(entries({"entries":d[k]}) if isinstance(d[k], list) else entries(d[k]))
    return out
def sentences(d):
    for key in ("sentences","cues"):
        if isinstance(d.get(key), list): return d[key]
    out = []
    for p in d.get("paragraphs", []):
        if isinstance(p.get("sentences"), list): out.extend(p["sentences"])
        elif isinstance(p.get("text"),str): out.append(p)
    return out
def check(ch, dictionary):
    idx = entries(dictionary)
    idx.update(entries(ch.get("dictionary",{})))
    if not sentences(ch):
        raise ValueError("No supported sentences/cues/paragraphs found")
    missing, invalid = set(), []
    def verify(a,t,ident,unit):
        if not ident or ident not in idx: missing.add(str(ident))
        s,e = a.get("start"),a.get("end")
        if type(s) is not int or type(e) is not int or s<0 or e<=s:
            invalid.append(str(ident)); return
        surface=a.get("surface")
        candidates=[]
        if e<=len(t): candidates.append(t[s:e])
        if unit!="codepoint":
            try:
                b=t.encode("utf-16-le")
                if 2*e<=len(b): candidates.append(b[2*s:2*e].decode("utf-16-le"))
            except UnicodeError: pass
        if not candidates or (surface is not None and surface not in candidates):
            invalid.append(str(ident))
    def word(a,t,unit):
        verify(a,t,a.get("entry_id"),unit)
        for c in a.get("components",[]): word(c,t,unit)
    for s in sentences(ch):
        t=s.get("text","")
        for a in s.get("reading_units",s.get("vocabulary_annotations",[])): word(a,t,ch.get("offset_unit"))
        for a in s.get("grammar_annotations",[]):
            for part in a.get("segments",[a]): verify(part,t,a.get("entry_id"),ch.get("offset_unit"))
    if missing or invalid:
        raise ValueError(f"missing entry IDs: {sorted(missing)[:20]}; invalid offsets: {invalid[:20]}")
def build():
    result=[]
    warnings=[]
    for folder in sorted(STORIES.glob("*")):
        if not folder.is_dir() or not SAFE.fullmatch(folder.name): continue
        meta=folder/"book.json"
        if not meta.exists():
            warnings.append(f"{rel(folder)}: missing book.json"); continue
        try:
            book=read(meta)
            if not isinstance(book,dict) or not book.get("title"): raise ValueError("book.json needs title")
        except (ValueError,OSError) as exc:
            warnings.append(f"{rel(meta)}: {exc}"); continue
        for edition in sorted(folder.iterdir()):
            if not edition.is_dir() or "-" not in edition.name: continue
            lang,level=edition.name.split("-",1)
            level=level.upper()
            if level not in LEVELS.get(lang,set()): continue
            chapters=[]
            paths=[p for p in edition.glob("ch*.json") if CHAPTER.fullmatch(p.name)]
            for p in sorted(paths,key=lambda x:int(CHAPTER.fullmatch(x.name)[1])):
                dp=p.with_name(p.stem+"-dictionary.json")
                if not dp.is_file():
                    warnings.append(f"{rel(p)}: waiting for dictionary"); continue
                try:
                    ch,d=read(p),read(dp)
                    if ch.get("language") not in (None,lang): raise ValueError("language mismatch")
                    check(ch,d)
                except (ValueError,OSError,TypeError,AttributeError,KeyError) as exc:
                    warnings.append(f"{rel(p)}: {exc}"); continue
                n=int(CHAPTER.fullmatch(p.name)[1])
                chapters.append({"id":p.stem,"title":localized(ch.get("title"),lang) or (f"第{n}章" if lang=="ja" else f"Chapter {n}"),"file":rel(p),"dictionary":rel(dp)})
            if not chapters: continue
            result.append({"id":folder.name+"-"+edition.name,"title":localized(book["title"],lang) or folder.name,"author":localized(book.get("author",""),lang),"subtitle":localized(book.get("subtitle",""),lang),"genre":book.get("genre",book.get("genres",["other"])),"language":lang,"level":level,"chapters":chapters})
    OUT.parent.mkdir(parents=True,exist_ok=True)
    OUT.write_text(json.dumps({"schema_version":"1.0.0","stories":result},ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    for w in warnings: print("WARNING:",w,file=sys.stderr)
    print(f"Catalog built: {len(result)} editions, {sum(len(s['chapters']) for s in result)} chapters.")
if __name__=="__main__":
    build()
