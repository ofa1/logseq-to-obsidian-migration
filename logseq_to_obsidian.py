import os,re,shutil,argparse,sys,yaml,unicodedata,urllib.parse
from datetime import datetime, timezone

# Logseq URL-encodes certain chars in page filenames on disk (e.g. ":" → "%3A")
# but keeps the decoded form in content links (e.g. [[1:1 with Kris]] → 1%3A1 with Kris.md).
# When decoding for the Obsidian layout we also sanitize chars that are illegal or awkward
# on macOS/Windows/cloud sync (: / ? * | < > ").
_LOGSEQ_FS_ENCODE = {":":"%3A","/":"%2F","?":"%3F","*":"%2A","|":"%7C","<":"%3C",">":"%3E",'"':"%22"}
_FS_ILLEGAL_MAP = {":":"-","/":"-","\\":"-","?":"","*":"","|":"-","<":"",">":"",'"':""}
def decode_basename(name):
    """URL-decode a Logseq filename stem and sanitize filesystem-illegal chars."""
    s=urllib.parse.unquote(name)
    for bad,good in _FS_ILLEGAL_MAP.items(): s=s.replace(bad,good)
    return s
def namespace_to_path(stem,sep="___"):
    """Translate a Logseq namespace stem into a path-style stem.

    Logseq encodes namespace hierarchy in the filename with a triple-underscore
    separator: `knowledge___BullMQ Patterns.md` represents page `knowledge/BullMQ Patterns`.
    Returns the stem unchanged if no separator is present.
    """
    if sep not in stem: return stem
    return "/".join(p.strip() for p in stem.split(sep) if p.strip())
def logseq_fs_encode(s):
    """Encode a human-readable page title the way Logseq stores it on disk."""
    for bad,good in _LOGSEQ_FS_ENCODE.items(): s=s.replace(bad,good)
    return s
def slug(s): s=unicodedata.normalize("NFKD",s).encode("ascii","ignore").decode("ascii"); s=re.sub(r"[\s_]+","-",s.strip()); s=re.sub(r"[^a-zA-Z0-9\/\-]","",s); s=re.sub(r"-+","-",s).strip("-"); return s.lower()
def parse_frontmatter(text):
    if text.startswith('---\n'):
        i=text.find('\n---\n',4)
        if i!=-1:
            y=text[4:i]; b=text[i+5:]
            try:
                return (yaml.safe_load(y) or {},b)
            except yaml.YAMLError:
                return ({},text)
    return ({},text)
def dump_frontmatter(meta): return '---\n'+yaml.safe_dump(meta,sort_keys=True,allow_unicode=True).strip()+"\n---\n"
def is_code_fence(line,flag):
    if re.match(r"^\s*```",line): return not flag
    return flag
_ORDINAL_SUFFIX_RE=re.compile(r"\b([0-9]{1,2})(st|nd|rd|th)\b",flags=re.IGNORECASE)
def _strip_ordinal(s):
    """Strip English ordinal suffixes so strptime can parse Logseq's natural dates.

    Logseq's UI writes dates as `Oct 7th, 2025` / `Nov 21st, 2025`. datetime.strptime
    has no format spec that matches the suffix, so we drop it (`Oct 7, 2025`).
    """
    return _ORDINAL_SUFFIX_RE.sub(r"\1",s)
def to_iso_date(s):
    s=s.strip()
    m=re.match(r"\[\[([0-9]{4})[_\-]([0-9]{2})[_\-]([0-9]{2})\]\]",s);
    if m: return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    m=re.match(r"([0-9]{4})[_\-]([0-9]{2})[_\-]([0-9]{2})",s)
    if m: return f"{m.group(1)}-{m.group(2)}-{m.group(3)}"
    candidate=_strip_ordinal(s)
    for fmt in ["%Y-%m-%d","%Y_%m_%d","%b %d, %Y","%B %d, %Y","%d %b %Y","%d %B %Y"]:
        try: return datetime.strptime(candidate,fmt).strftime("%Y-%m-%d")
        except: pass
    return None
def split_list_tags(v):
    parts=[]
    for x in re.split(r",|\s{2,}",v):
        x=x.strip()
        if not x: continue
        if x.startswith("[[") and x.endswith("]]"): x=x[2:-2]
        if x.startswith("#["): x=re.sub(r"^#\[\[|\]\]$","",x)
        if x.startswith("#"): x=x[1:]
        parts.append(slug(x))
    return [p for p in parts if p]
def md_path_title(root,fp):
    rel=os.path.relpath(fp,root)
    if rel.endswith(".md"): rel=rel[:-3]
    return rel.replace("\\","/")
def hyphen_date_name(name):
    m=re.match(r"^([0-9]{4})[_\-]([0-9]{2})[_\-]([0-9]{2})$",name);
    return f"{m.group(1)}-{m.group(2)}-{m.group(3)}" if m else None
def convert_file(src_root,out_root,fp,opts,uuid_to_file,anchor_targets,rename_map=None):
    with open(fp,"r",encoding="utf-8") as f: text=f.read()
    meta,body=parse_frontmatter(text)
    lines=body.splitlines()
    code=False
    # collect per-file tags from tags:: page-level properties at top
    page_tags=set()
    # pass 1: detect id:: for blocks, scheduled/deadline linkages, collect page properties
    last_block_idx=None; block_props={}
    for i,line in enumerate(lines):
        code=is_code_fence(line,code)
        if code: continue
        if re.match(r"^\s*$",line): continue
        if re.match(r"^\s*[-*]\s",line) or not line.startswith((" ","\t")): last_block_idx=i
        m=re.match(r"^\s*([A-Za-z0-9_\-]+)::\s*(.+?)\s*$",line)
        if m:
            k,v=m.group(1).lower(),m.group(2).strip()
            if k=="tags" and (last_block_idx is None or i<5):
                page_tags.update(split_list_tags(v));
            if k in ("id","scheduled","deadline","due","created","updated"):
                if last_block_idx is not None:
                    d=block_props.get(last_block_idx,{})
                    d[k]=v; block_props[last_block_idx]=d
    # insert ^uuid anchors
    for idx,props in block_props.items():
        if "id" in props:
            uid=re.sub(r"[^\w\-]","",props["id"])
            if uid:
                anchor_targets[uid]=(fp,idx)
                if "^"+uid not in lines[idx]: lines[idx]=lines[idx].rstrip()+" ^"+uid
    # convert tasks + scheduled/deadline to Tasks syntax and TODO/DONE → checkboxes
    def task_status(line):
        m=re.match(r"^(\s*[-*]\s+)(TODO|DOING|NOW|LATER|WAITING|CANCELED|CANCELLED|DONE)\s+(.*)$",line,flags=re.IGNORECASE)
        if not m: return None
        pre,kw,rest=m.groups(); kw=kw.upper()
        if kw in ("DONE","CANCELED","CANCELLED"): box="[x]"; tag="status/done" if opts.status_tags else None
        else: box="[ ]"; tag={"DOING":"status/doing","NOW":"status/now","LATER":"status/later","WAITING":"status/waiting","TODO":"status/todo"}.get(kw)
        if opts.status_tags and tag: rest=(rest+" #"+tag).rstrip()
        return pre+box+" "+rest
    for i in range(len(lines)):
        code=is_code_fence(lines[i],code)
        if code: continue
        ts=task_status(lines[i])
        if ts: lines[i]=ts
        if i in block_props:
            bp=block_props[i]
            for key,icon in (("scheduled","⏳"),("deadline","📅"),("due","📅")):
                if key in bp:
                    iso=to_iso_date(bp[key])
                    if iso and re.search(r"\[\s.\]",lines[i]):
                        if f"{icon} " not in lines[i]: lines[i]=lines[i].rstrip()+f" {icon} {iso}"
    # rewrite wikilinks whose target was renamed (decode-filenames etc.) BEFORE the hashtag-slug pass
    if rename_map:
        for i in range(len(lines)):
            code=is_code_fence(lines[i],code)
            if code: continue
            lines[i]=rewrite_filename_links(lines[i],rename_map)
    # rewrite asset refs ../assets/X -> <configured-dir>/X
    assets_dir=getattr(opts,"assets_dir",None)
    if assets_dir and assets_dir!="assets":
        for i in range(len(lines)):
            code=is_code_fence(lines[i],code)
            if code: continue
            lines[i]=re.sub(r"\.\./assets/",f"{assets_dir}/",lines[i])
    # convert #[[Tag With Spaces]] per --hashtag-pagerefs mode ; [[YYYY_MM_DD]] → [[YYYY-MM-DD]]
    # plus optionally: Logseq's natural-language dates  [[Oct 7th, 2025]] → [[2025-10-07]]
    convert_natural=getattr(opts,"convert_natural_dates",False)
    hashtag_mode=getattr(opts,"hashtag_pagerefs","slug")
    def repl_natural(m):
        inner=m.group(1)
        iso=to_iso_date(inner)
        return f"[[{iso}]]" if iso else m.group(0)
    def repl_hashtag(m):
        inner=m.group(1)
        if hashtag_mode=="wikilink": return f"[[{inner}]]"
        if hashtag_mode=="literal": return m.group(0)  # keep #[[...]] verbatim
        if hashtag_mode=="slug-no-spaces":
            # Keep capitalization, swap spaces/underscores for hyphens (non-lossy)
            s=re.sub(r"[\s_]+","-",inner.strip())
            return "#"+re.sub(r"-+","-",s).strip("-")
        # default: slug (legacy behavior)
        return "#"+slug(inner)
    for i in range(len(lines)):
        code=is_code_fence(lines[i],code)
        if code: continue
        lines[i]=re.sub(r"#\[\[([^\]]+)\]\]",repl_hashtag,lines[i])
        lines[i]=re.sub(r"\[\[([0-9]{4})_([0-9]{2})_([0-9]{2})\]\]",r"[[\1-\2-\3]]",lines[i])
        if convert_natural:
            lines[i]=re.sub(r"\[\[([A-Za-z]+ [0-9]{1,2}(?:st|nd|rd|th)?, [0-9]{4})\]\]",repl_natural,lines[i])
    # rewrite ((uuid)) → [[path#^uuid]]
    def replace_block_refs(line):
        def repl(m):
            uid=m.group(1)
            if uid in uuid_to_file:
                tfile=uuid_to_file[uid]
                title=md_path_title(out_root or src_root,tfile)
                return f"[[{title}#^{uid}]]"
            return m.group(0)
        return re.sub(r"\(\(([a-f0-9\-]{6,})\)\)",repl,line,flags=re.IGNORECASE)
    for i in range(len(lines)):
        code=is_code_fence(lines[i],code)
        if code: continue
        lines[i]=replace_block_refs(lines[i])
    # page-level tags → YAML tags
    if opts.frontmatter:
        if page_tags:
            mtags=set([slug(t) for t in page_tags if t])
            old=set(meta.get("tags",[])) if isinstance(meta.get("tags"),list) else set()
            meta["tags"]=sorted(old.union(mtags))
        # file-level date for journals or existing created::
        base=os.path.splitext(os.path.basename(fp))[0]
        d=hyphen_date_name(base)
        if not d:
            for k in ("date","created","updated"):
                if k in meta and isinstance(meta[k],str) and to_iso_date(meta[k]): d=to_iso_date(meta[k]); break
        if not d and any(k in block_props.get(i,{}) for i in block_props for k in ("created","updated")):
            for i in block_props:
                for k in ("created","updated"):
                    if k in block_props[i]:
                        iso=to_iso_date(block_props[i][k])
                        if iso: d=iso; break
                if d: break
        if d: meta["date"]=d
    # optionally strip properties lines we converted
    if opts.strip_properties:
        new=[]
        code=False
        for i,line in enumerate(lines):
            code=is_code_fence(line,code)
            if code: new.append(line); continue
            m=re.match(r"^\s*([A-Za-z0-9_\-]+)::\s*(.+?)\s*$",line)
            if m and m.group(1).lower() in ("id","tags","scheduled","deadline","due","created","updated"):
                continue
            new.append(line)
        lines=new
    body="\n".join(lines).rstrip()+"\n"
    out_text=(dump_frontmatter(meta)+body) if opts.frontmatter and meta else (body if not text.startswith('---\n') else '---\n'+yaml.safe_dump(meta,sort_keys=True,allow_unicode=True).strip()+"\n---\n"+body)
    out_fp=fp
    if opts.out:
        out_fp=os.path.join(opts.out,os.path.relpath(fp,src_root)); os.makedirs(os.path.dirname(out_fp),exist_ok=True)
    if opts.dry_run: return {"out":out_fp,"changed":out_text!=text}
    with open(out_fp,"w",encoding="utf-8") as f: f.write(out_text)
    return {"out":out_fp,"changed":out_text!=text}
def build_uuid_index(src_root):
    idx={}
    for root,_,files in os.walk(src_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            fp=os.path.join(root,fn)
            try:
                with open(fp,"r",encoding="utf-8") as f: text=f.read()
            except: continue
            _,body=parse_frontmatter(text)
            for m in re.finditer(r"^\s*id::\s*([A-Za-z0-9\-\_]+)\s*$",body,flags=re.MULTILINE):
                uid=re.sub(r"[^\w\-]","",m.group(1))
                if uid and uid not in idx: idx[uid]=fp
    return idx
def relocate_assets(work_root,opts):
    """Move `assets/` into the configured Obsidian attachments dir and rewrite content refs.

    Logseq stores binary attachments under `assets/` at the graph root and references them
    via `../assets/foo.png` (relative from pages/ or journals/). Obsidian has no fixed
    convention -- the common choice is `attachments/`. Moving the directory here, and doing
    the content rewrites in convert_file, keeps everything self-contained.

    Returns the asset dir name that was created, or None if no assets existed.
    """
    dest=getattr(opts,"assets_dir",None)
    if not dest: return None
    src_assets=os.path.join(work_root,"assets")
    if not os.path.isdir(src_assets): return None
    dst_assets=os.path.join(work_root,dest)
    if opts.dry_run: return dest
    os.makedirs(dst_assets,exist_ok=True)
    for fn in os.listdir(src_assets):
        s=os.path.join(src_assets,fn); d=os.path.join(dst_assets,fn)
        if os.path.exists(d):
            print(f"WARN: asset {d} already exists, skipping",file=sys.stderr); continue
        shutil.move(s,d)
    # Leave the (possibly empty) `assets/` dir in place so a re-run is a no-op;
    # it would be harmless in Obsidian anyway.
    try:
        if not os.listdir(src_assets): os.rmdir(src_assets)
    except OSError: pass
    return dest
def archive_whiteboards(work_root,opts):
    """Move `whiteboards/` out of the way.

    Logseq whiteboards are .edn (Clojure data) files that Obsidian cannot render. We move
    them under `_archive/whiteboards/` so they're preserved for later manual conversion
    but don't confuse Obsidian's file explorer.
    """
    if not getattr(opts,"archive_whiteboards",False): return None
    src_wb=os.path.join(work_root,"whiteboards")
    if not os.path.isdir(src_wb): return None
    dst_wb=os.path.join(work_root,"_archive","whiteboards")
    if opts.dry_run: return dst_wb
    os.makedirs(dst_wb,exist_ok=True)
    for fn in os.listdir(src_wb):
        s=os.path.join(src_wb,fn); d=os.path.join(dst_wb,fn)
        if os.path.exists(d):
            print(f"WARN: whiteboard {d} already exists, skipping",file=sys.stderr); continue
        shutil.move(s,d)
    try:
        if not os.listdir(src_wb): os.rmdir(src_wb)
    except OSError: pass
    return dst_wb
# Patterns we can't auto-convert; surface them in MIGRATION-REPORT.md so the user knows
# what needs manual follow-up.
_UNCONVERTIBLE_PATTERNS = [
    ("query",re.compile(r"\{\{query\s")),
    ("embed",re.compile(r"\{\{embed\s")),
    ("renderer",re.compile(r"\{\{renderer\s")),
]
def scan_unconvertible(work_root):
    """Walk markdown files and record lines containing Logseq features Obsidian can't render.

    Returns {pattern_name: [(relpath, line_number, raw_line)]}.
    """
    found={name:[] for name,_ in _UNCONVERTIBLE_PATTERNS}
    for root,_,files in os.walk(work_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            fp=os.path.join(root,fn)
            rel=os.path.relpath(fp,work_root)
            try:
                with open(fp,"r",encoding="utf-8") as f: lines=f.readlines()
            except OSError: continue
            for i,line in enumerate(lines,1):
                for name,pat in _UNCONVERTIBLE_PATTERNS:
                    if pat.search(line): found[name].append((rel,i,line.rstrip()))
    return found
def write_migration_report(work_root,opts,stats):
    """Write a human-readable MIGRATION-REPORT.md describing the run.

    Lists the flags used, file/journal/asset counts, and any Logseq-only features
    (queries, embeds, renderers) that the user needs to handle by hand.
    Skipped entirely on dry-run so we don't touch the output directory.
    """
    if not getattr(opts,"write_report",False): return None
    if opts.dry_run: return None
    report_path=os.path.join(work_root,"MIGRATION-REPORT.md")
    unconvertible=scan_unconvertible(work_root)
    ts=datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%SZ")
    lines=[
        "# Logseq → Obsidian Migration Report",
        "",
        f"Generated at {ts} by `logseq_to_obsidian.py`.",
        "",
        "## Flags used",
        "",
        "```",
    ]
    for attr in ("rename_journals","frontmatter","status_tags","strip_properties",
                 "decode_filenames","namespace_to_folders","convert_natural_dates",
                 "hashtag_pagerefs","assets_dir","archive_whiteboards"):
        lines.append(f"  --{attr.replace('_','-')} = {getattr(opts,attr,None)!r}")
    lines.append("```")
    lines.append("")
    lines.append("## Summary")
    lines.append("")
    for k,v in stats.items(): lines.append(f"- **{k}**: {v}")
    lines.append("")
    lines.append("## Manual follow-up")
    lines.append("")
    total=sum(len(v) for v in unconvertible.values())
    if total==0:
        lines.append("No Logseq-only features detected. Nothing to clean up.")
    else:
        lines.append(f"Found **{total}** occurrence(s) of Logseq features that Obsidian does not render.")
        lines.append("Review each one and replace with a Dataview query, a static list, or a comment.")
        lines.append("")
        for name,hits in unconvertible.items():
            if not hits: continue
            lines.append(f"### `{{{{{name}}}}}`  ({len(hits)} occurrence(s))")
            lines.append("")
            for rel,ln,raw in hits[:50]:
                lines.append(f"- `{rel}:{ln}` — {raw}")
            if len(hits)>50: lines.append(f"- … and {len(hits)-50} more")
            lines.append("")
    with open(report_path,"w",encoding="utf-8") as f: f.write("\n".join(lines)+"\n")
    return report_path
def maybe_copy_tree(src,out):
    if not out: return
    if os.path.abspath(src)==os.path.abspath(out): return
    if os.path.exists(out): 
        # If output exists, copy files from src to out
        for root, dirs, files in os.walk(src):
            rel_path = os.path.relpath(root, src)
            out_dir = os.path.join(out, rel_path)
            os.makedirs(out_dir, exist_ok=True)
            for file in files:
                src_file = os.path.join(root, file)
                out_file = os.path.join(out_dir, file)
                if not os.path.exists(out_file):
                    shutil.copy2(src_file, out_file)
    else: 
        shutil.copytree(src,out,dirs_exist_ok=True)
def build_filename_rename_map(src_root,opts):
    """Walk src_root and return {old_stem: new_stem_or_path} for files that will be renamed.

    The returned map keys are the on-disk filename stems (relative basename, no `.md`),
    values are either a new stem (same directory) or a `subdir/new_stem` form indicating
    the file should be moved into a new subdirectory. Later passes (`apply_filename_rewrites`
    and `rewrite_filename_links`) consume the map to do both the disk move and the content
    rewrite.

    Only populated when the relevant flags are set. Designed to be extended by later
    features so all filename rewrites funnel through one map.
    """
    m={}
    decode=getattr(opts,"decode_filenames",False)
    ns=getattr(opts,"namespace_to_folders",False)
    if not (decode or ns): return m
    for root,_,files in os.walk(src_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            stem=fn[:-3]
            new_stem=stem
            if decode: new_stem=decode_basename(new_stem)
            if ns: new_stem=namespace_to_path(new_stem)
            if new_stem!=stem: m[stem]=new_stem
    return m
def rewrite_filename_links(line,rename_map):
    """Rewrite [[X]] and #[[X]] references whose target appears in rename_map.

    Handles the variants a Logseq user may have written:
      * the on-disk stem with URL encoding (`1%3A1 with Kris`)
      * the on-disk stem with `___` namespace separator (`knowledge___BullMQ Patterns`)
      * the decoded in-content form (`1:1 with Kris`)
      * the Logseq UI's namespace form (`knowledge/BullMQ Patterns`)
    For namespace links we strip the namespace prefix in the rewrite, matching
    Obsidian's idiomatic short-link style when "Shortest path when possible" is on.
    """
    if not rename_map: return line
    # Derive extra lookup forms for the namespace case
    ns_forms={}
    for old,new in rename_map.items():
        if "/" in new and "___" in old:
            ns_forms[old.replace("___","/")]=new
    def repl(m):
        hashp,target,alias=m.group(1) or "",m.group(2),m.group(3) or ""
        new=rename_map.get(target)
        if new is None:
            encoded=logseq_fs_encode(target)
            if encoded in rename_map: new=rename_map[encoded]
        if new is None and target in ns_forms: new=ns_forms[target]
        return f"{hashp}[[{new}{alias}]]" if new else m.group(0)
    return re.sub(r"(#?)\[\[([^\[\]|]+?)(\|[^\]]*)?\]\]",repl,line)
def apply_filename_rewrites(work_root,rename_map,opts):
    """Rename/move files on disk according to rename_map. Returns (old,new) tuples.

    When the target contains a `/`, the file is moved into a nested subdirectory
    relative to its current directory. This powers both --decode-filenames
    (in-place stem change) and --namespace-to-folders (stem -> subdir/stem).
    """
    renames=[]
    if not rename_map: return renames
    for root,_,files in os.walk(work_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            stem=fn[:-3]
            if stem in rename_map:
                new_rel=rename_map[stem]+".md"
                dst=os.path.join(root,new_rel)
                src=os.path.join(root,fn)
                if src==dst: continue
                if opts.dry_run: renames.append((src,dst))
                else:
                    if os.path.exists(dst) and os.path.abspath(src)!=os.path.abspath(dst):
                        print(f"WARN: target {dst} already exists, skipping rename of {src}",file=sys.stderr); continue
                    os.makedirs(os.path.dirname(dst),exist_ok=True)
                    os.rename(src,dst); renames.append((src,dst))
    return renames
def rename_journals(out_root,opts):
    if not opts.rename_journals: return []
    renames=[]
    for root,_,files in os.walk(out_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            base=fn[:-3]; new=hyphen_date_name(base)
            if new and new!=base:
                src=os.path.join(root,fn); dst=os.path.join(root,new+".md")
                if opts.dry_run: renames.append((src,dst))
                else: os.rename(src,dst); renames.append((src,dst))
    return renames
def main():
    p=argparse.ArgumentParser()
    p.add_argument("--src",required=True)
    p.add_argument("--out")
    p.add_argument("--dry-run",action="store_true")
    p.add_argument("--rename-journals",action="store_true")
    p.add_argument("--frontmatter",action="store_true")
    p.add_argument("--status-tags",action="store_true")
    p.add_argument("--strip-properties",action="store_true")
    p.add_argument("--decode-filenames",action="store_true",help="URL-decode Logseq filename stems (e.g. 1%%3A1 with Kris.md -> 1-1 with Kris.md) and rewrite [[...]] / #[[...]] references accordingly.")
    p.add_argument("--namespace-to-folders",action="store_true",help="Split Logseq namespace stems (e.g. knowledge___BullMQ Patterns.md) into real folder hierarchy (knowledge/BullMQ Patterns.md) and rewrite references.")
    p.add_argument("--convert-natural-dates",action="store_true",help="Rewrite Logseq's natural-language date links ([[Oct 7th, 2025]], [[November 21st, 2025]]) to ISO [[YYYY-MM-DD]]. Pairs with --rename-journals so the references resolve in Obsidian.")
    p.add_argument("--hashtag-pagerefs",choices=["slug","wikilink","literal","slug-no-spaces"],default="slug",help="How to convert #[[Page Name]] references. slug (default, legacy): #page-name - lossy, disconnects from the page. wikilink: [[Page Name]] - rewrites to a plain wikilink, preserves page linkage. literal: keep #[[Page Name]] verbatim (Obsidian 1.4+ supports this). slug-no-spaces: #Page-Name keeping capitalization.")
    p.add_argument("--assets-dir",default=None,help="Move `assets/` to this subdirectory name (e.g. `attachments`) and rewrite `../assets/X` references in content. Leave unset to keep Logseq's `assets/` layout.")
    p.add_argument("--archive-whiteboards",action="store_true",help="Move `whiteboards/` (Logseq's .edn files) under `_archive/whiteboards/` so Obsidian doesn't try to render them.")
    p.add_argument("--write-report",action="store_true",help="Write MIGRATION-REPORT.md in the output directory summarizing flags used, counts, and any Logseq-only features ({{query}}, {{embed}}, {{renderer}}) that need manual follow-up.")
    args=p.parse_args()
    src=os.path.abspath(args.src); out=os.path.abspath(args.out) if args.out else None
    maybe_copy_tree(src,out)
    work_root=out or src
    rename_map=build_filename_rename_map(work_root,args)
    uuid_to_file=build_uuid_index(work_root)
    anchor_targets={}
    changed=0; total=0
    for root,_,files in os.walk(work_root):
        for fn in files:
            if not fn.lower().endswith(".md"): continue
            fp=os.path.join(root,fn)
            res=convert_file(work_root,work_root,fp,args,uuid_to_file,anchor_targets,rename_map=rename_map)
            total+=1; changed+=1 if res["changed"] else 0
    file_renames=apply_filename_rewrites(work_root,rename_map,args)
    renames=rename_journals(work_root,args)
    assets_moved=relocate_assets(work_root,args)
    wb_archived=archive_whiteboards(work_root,args)
    stats={
        "files_processed":total,
        "files_changed":changed,
        "filenames_renamed":len(file_renames),
        "journals_renamed":len(renames),
        "assets_moved_to":assets_moved,
        "whiteboards_archived_to":wb_archived,
    }
    report_path=write_migration_report(work_root,args,stats)
    print(f"Processed {total} files; changed {changed}. Renamed {len(file_renames)} filenames, {len(renames)} journals.")
    if assets_moved: print(f"Moved assets/ -> {assets_moved}/")
    if wb_archived: print(f"Archived whiteboards -> {wb_archived}")
    if report_path: print(f"Wrote report: {report_path}")
    if args.dry_run:
        for s,d in file_renames: print(f"RENAME (decode): {s} -> {d}")
        for s,d in renames: print(f"RENAME (journal): {s} -> {d}")
if __name__=="__main__": main()
