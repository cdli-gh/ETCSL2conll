"""Command-line interface (argparse; the core stays stdlib-only)."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .atfconv import ATF2Conll, ConverterError
from .cdli_api import CDLIClient
from . import crosswalk as crosswalk_mod
from .crosswalk import Crosswalk, TRANSLITERATIONS
from .merge import ConllMerge, MergeError
from .pipeline import Pipeline

HERE = Path(__file__).resolve().parent.parent
DEFAULT_ETCSL = HERE / "data" / "ota" / "extracted" / "etcsl" / "transliterations"
# The full CDLI dump from `python3 download_all.py` -- the whole catalogue and
# every inscription, filtered locally. Not a search export and not fish-specific.
DEFAULT_CAT = HERE / "data" / "cdli_cat.csv"
DEFAULT_ATF = HERE / "data" / "cdli_all.atf"
# ORACC UCSL states the ETCSL->Q mapping outright, one composite ATF per ETCSL
# text. Authoritative where ours is inferred from exemplars; see
# Crosswalk.from_ucsl.
DEFAULT_UCSL = HERE / "data" / "ucsl" / "etcsl" / "00atf"   # clone of oracc/ucsl
DEFAULT_UCSL_CAT = HERE / "data" / "ucsl" / "00src" / "ucsl-etcsl.tsv"


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="etcsl2conll",
        description="Convert ETCSL composites to CDLI-CoNLL and reconcile them "
                    "against CDLI ATF via atf2conll + CoNLL-Merge.",
    )
    sub = p.add_subparsers(dest="cmd", required=True)

    # crosswalk
    c = sub.add_parser("crosswalk", help="build the ETCSL<->CDLI id crosswalk")
    c.add_argument("--catalogue-csv", type=Path, action="append", default=None,
                   help=f"full CDLI catalogue CSV (default: {DEFAULT_CAT})")
    c.add_argument("--resource", default=TRANSLITERATIONS)
    c.add_argument("--ucsl", type=Path, default=None, help=f"UCSL etcsl/00atf (default: {DEFAULT_UCSL})")
    c.add_argument("--no-ucsl", action="store_true", help="ignore UCSL; infer composites from exemplars only")
    c.add_argument("-o", "--out", type=Path, default=Path("out/crosswalk.csv"))

    # convert
    v = sub.add_parser("convert", help="ETCSL XML -> CDLI-CoNLL only (no CDLI check)")
    v.add_argument("--etcsl", type=Path, default=DEFAULT_ETCSL)
    v.add_argument("-o", "--out", type=Path, default=Path("out"))
    v.add_argument("--surface", default="a", help="surface prefix for IDs (composite ATF uses @surface a)")
    v.add_argument("--limit", type=int)
    v.add_argument("--only", action="append", help="ETCSL id, e.g. c.1.1.1 (repeatable)")

    # records
    rec = sub.add_parser(
        "records",
        help="propose CDLI records for compositions CDLI has no entry for",
    )
    rec.add_argument("--etcsl", type=Path, default=DEFAULT_ETCSL)
    rec.add_argument("--report", type=Path, default=Path("out/report.csv"),
                     help="report.csv from a previous `run`")
    rec.add_argument("--catalogue-csv", type=Path, action="append", default=None)
    rec.add_argument("--crosswalk", type=Path, default=Path("out/crosswalk.csv"))
    rec.add_argument("-o", "--out", type=Path, default=Path("out/new_records"))

    # epsd2-links
    e = sub.add_parser(
        "epsd2-links",
        help="add the ePSD2/literary external-resource link to CDLI's literary composites",
    )
    e.add_argument("--catalogue-csv", type=Path, action="append", default=None,
                   help=f"full CDLI catalogue CSV (default: {DEFAULT_CAT})")
    e.add_argument("--cache", type=Path, default=HERE / "data" / "epsd2-literary.zip",
                   help="ORACC project dump (downloaded once)")
    e.add_argument("--etcsl", type=Path, default=DEFAULT_ETCSL)
    e.add_argument("--ucsl", type=Path, default=None,
                   help=f"UCSL etcsl/00atf, for the ETCSL id (default: {DEFAULT_UCSL})")
    e.add_argument("--with-text-only", action="store_true",
                   help="link only the Q's that have an edition, not catalogue-only entries")
    e.add_argument("-o", "--out", type=Path, default=Path("out/epsd2_literary_links.csv"))

    # witness-links
    w = sub.add_parser(
        "witness-links",
        help="link ETCSL witnesses to the composite they attest",
    )
    w.add_argument("--catalogue-csv", type=Path, action="append", default=None)
    w.add_argument("--ucsl-cat", type=Path, default=DEFAULT_UCSL_CAT,
                   help=f"UCSL ETCSL catalogue tsv (default: {DEFAULT_UCSL_CAT})")
    w.add_argument("-o", "--out", type=Path, default=Path("out/witness_composite_links.csv"))

    # run
    r = sub.add_parser("run", help="full pipeline: convert + CDLI check + merge")
    r.add_argument("--etcsl", type=Path, default=DEFAULT_ETCSL)
    r.add_argument("--catalogue-csv", type=Path, action="append", default=None,
                   help=f"full CDLI catalogue CSV (default: {DEFAULT_CAT})")
    r.add_argument("--crosswalk", type=Path, help="prebuilt crosswalk.csv")
    r.add_argument("--local-atf", type=Path, action="append", default=None,
                   help=f"local ATF dump (default: {DEFAULT_ATF})")
    r.add_argument("-o", "--out", type=Path, default=Path("out"))
    r.add_argument("--cache", type=Path, default=Path(".cdli_cache"))
    r.add_argument("--conll-merge", type=Path, default=HERE / ".conll-merge",
                   help="checkout of acoli-repo/conll-merge (cloned+built if absent)")
    r.add_argument("--surface", default="a")
    r.add_argument("--limit", type=int)
    r.add_argument("--only", action="append")
    r.add_argument("--ucsl", type=Path, default=None)
    r.add_argument("--no-ucsl", action="store_true", help="ignore UCSL; infer from exemplars only")
    r.add_argument("--no-merge", action="store_true", help="stop before reconciliation")
    return p


def _crosswalk(args) -> Crosswalk:
    """Crosswalk from the full local catalogue dump."""
    cats = getattr(args, "catalogue_csv", None) or ([DEFAULT_CAT] if DEFAULT_CAT.exists() else [])
    if not cats:
        print(
            f"error: no catalogue at {DEFAULT_CAT}.\n"
            "Download the full CDLI dump first:  python3 download_all.py",
            file=sys.stderr,
        )
        return Crosswalk()
    xw = Crosswalk()
    for path in cats:
        if not Path(path).exists():
            print(f"warning: catalogue not found: {path}", file=sys.stderr)
            continue
        xw.update(Crosswalk.from_catalogue(Path(path)))

    # Prefer UCSL's stated mapping over our inference where available.
    ucsl = getattr(args, "ucsl", None) or DEFAULT_UCSL
    if not getattr(args, "no_ucsl", False) and Path(ucsl).exists():
        auth = Crosswalk.from_ucsl(Path(ucsl), DEFAULT_UCSL_CAT)
        auth.resolve_against(Path(cats[0]))
        before = len(xw.by_key)
        xw.adopt_composites(auth)
        print(f"UCSL: adopted {len(auth.by_key)} stated ETCSL->Q mappings "
              f"({len(xw.by_key) - before} texts CDLI had no link for)", file=sys.stderr)
    return xw


def _records(args) -> int:
    """Propose CDLI records for compositions CDLI has no entry for."""
    import csv as _csv

    from .etcsl import ETCSLParser, find_transliterations
    from . import records as rec

    if not Path(args.report).exists():
        print(f"error: no report at {args.report}. Run `etcsl2conll run` first.", file=sys.stderr)
        return 1
    cat = (args.catalogue_csv or [DEFAULT_CAT])[0]
    if not Path(cat).exists():
        print(f"error: no catalogue at {cat}. Run `python3 download_all.py` first.", file=sys.stderr)
        return 1

    xw = Crosswalk.load(args.crosswalk) if Path(args.crosswalk).exists() else Crosswalk()
    with open(args.report, encoding="utf-8", newline="") as fh:
        report = {r["etcsl_id"]: r for r in _csv.DictReader(fh)}

    # What each gap needs. ambiguous-key is excluded on purpose: the text may
    # already be in CDLI under a mangled key, so a new record could duplicate it.
    NEEDS = {
        "no-cdli-match": ("catalogue+atf", "no ETCSL link in CDLI at all"),
        "no-composite": ("catalogue+atf", "CDLI has exemplars but no composite artifact"),
        "no-atf": ("atf", "composite record exists but has no inscription"),
    }

    parser = ETCSLParser()
    out_dir = Path(args.out)
    atf_dir = out_dir / "atf"
    atf_dir.mkdir(parents=True, exist_ok=True)

    proposals: list[rec.Proposal] = []
    for path in find_transliterations(args.etcsl):
        row = report.get(path.stem)
        if not row or row["status"] not in NEEDS:
            continue
        needs, reason = NEEDS[row["status"]]
        comp = parser.parse(path)
        atf_path = atf_dir / f"{comp.etcsl_id}.atf"
        atf_path.write_text(rec.composite_atf(comp), encoding="utf-8")
        proposals.append(
            rec.Proposal(
                etcsl_id=comp.etcsl_id,
                title=comp.title,
                reason=reason,
                needs=needs,
                lines=len(comp.lines),
                tokens=sum(len(l.words) for l in comp.lines),
                exemplars=xw.exemplars(comp.etcsl_id),
                cdli_id=row.get("cdli_id", ""),
                composite_no=";".join(xw.composite_nos_for(comp.etcsl_id)),
                atf_path=str(atf_path),
            )
        )

    # Inherit period/genre/provenience from each composition's own exemplars.
    inherited = rec.inherit_from_exemplars(
        Path(cat), {p.etcsl_id: (p.exemplars or []) for p in proposals}
    )
    for p_ in proposals:
        p_.inherited = inherited.get(p_.etcsl_id, {})

    # Does CDLI already cover any of these under a suffixed Q (Q000377a/b)?
    conflicts = rec.find_q_conflicts(
        Path(cat), {p_.composite_no.split(";")[0] for p_ in proposals if p_.composite_no}
    )
    for p_ in proposals:
        p_.conflicts = conflicts.get(p_.composite_no.split(";")[0], [])

    columns = rec.catalogue_columns(Path(cat))
    written = rec.write_proposals(proposals, columns, out_dir)

    # Ambiguous keys need a human, not a record.
    amb = [r for r in report.values() if r["status"] == "ambiguous-key"]
    if amb:
        amb_path = out_dir / "ambiguous_keys.csv"
        with open(amb_path, "w", encoding="utf-8", newline="") as fh:
            w = _csv.writer(fh)
            w.writerow(["etcsl_id", "lossy_key", "title", "note"])
            for r in sorted(amb, key=lambda r: r["etcsl_id"]):
                w.writerow([
                    r["etcsl_id"], crosswalk_mod.lossy_key(r["etcsl_id"]),
                    r["title"], r["note"],
                ])
        written["ambiguous"] = amb_path

    clashing = [p for p in proposals if p.conflicts and p.needs == "catalogue+atf"]
    if clashing:
        print(f"\n{len(clashing)} proposal(s) may duplicate an existing CDLI composite:",
              file=sys.stderr)
        for p_ in clashing:
            existing = ", ".join(f"{q} ({pn})" for q, pn, _ in p_.conflicts)
            print(f"  {p_.etcsl_id} -> {p_.composite_no}: CDLI already has {existing}",
                  file=sys.stderr)
        print("  -> NOT proposed: CDLI's own division of the text stands "
              "(see manifest.csv `conflict`)\n", file=sys.stderr)

    new = sum(1 for p in proposals if p.needs == "catalogue+atf" and not p.conflicts)
    atf_only = sum(1 for p in proposals if p.needs == "atf")
    print(f"{len(proposals)} compositions need something from CDLI:")
    print(f"  {new:3}  new composite record + ATF  -> {written['catalogue']}")
    print(f"  {atf_only:3}  ATF only (record exists)    -> {atf_dir}/")
    if amb:
        print(f"  {len(amb):3}  ambiguous key, needs a human -> {written['ambiguous']}")
    if "review" in written:
        print(f"  review sheet: {written['review']}  <- send this one")
    print(f"  manifest: {written['manifest']}")
    return 0


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)

    if args.cmd == "crosswalk":
        xw = _crosswalk(args)
        xw.save(args.out)
        print(f"{len(xw)} links / {len(xw.by_key)} ETCSL texts -> {args.out}")
        return 0

    if args.cmd == "convert":
        from .etcsl import ETCSLParser, find_transliterations

        parser = ETCSLParser()
        files = find_transliterations(args.etcsl)
        if args.only:
            wanted = {o if o.startswith("c.") else f"c.{o}" for o in args.only}
            files = [f for f in files if f.stem in wanted]
        if args.limit:
            files = files[: args.limit]
        n = 0
        for path in files:
            comp = parser.parse(path)
            doc = comp.to_conll(surface=args.surface)
            doc.write(Path(args.out) / "etcsl" / f"{comp.etcsl_id}.conll")
            n += len(doc.tokens)
        print(f"{len(files)} texts, {n} tokens -> {Path(args.out) / 'etcsl'}")
        if parser.resolver.unknown:
            print(f"unknown entities: {parser.resolver.unknown}", file=sys.stderr)
        return 0

    if args.cmd == "records":
        return _records(args)

    if args.cmd == "witness-links":
        import csv as _csv
        from . import witnesses as wl

        cat = (args.catalogue_csv or [DEFAULT_CAT])[0]
        if not Path(cat).exists():
            print(f"error: no catalogue at {cat}. Run `python3 download_all.py` first.",
                  file=sys.stderr)
            return 1
        if not Path(args.ucsl_cat).exists():
            print(f"error: no UCSL catalogue at {args.ucsl_cat}.", file=sys.stderr)
            return 1
        resolver = wl.ETCSLResolver(wl.load_ucsl_map(Path(args.ucsl_cat)))
        updates, unresolved = wl.witness_links(Path(cat), resolver)
        if not updates:
            print("nothing to link: every ETCSL witness already names its composite")
            return 0

        args.out.parent.mkdir(parents=True, exist_ok=True)
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            wr = _csv.DictWriter(fh, fieldnames=["artifact_id", "composites"],
                                 extrasaction="ignore")
            wr.writeheader(); wr.writerows(updates)
        review = args.out.with_name(args.out.stem + "_review.csv")
        with open(review, "w", encoding="utf-8", newline="") as fh:
            wr = _csv.writer(fh)
            wr.writerow(["artifact_id", "etcsl_key", "composite", "match",
                         "designation", "composites"])
            for u in updates:
                wr.writerow([u["artifact_id"], u["_etcsl_key"], u["_composite"],
                             u["_match"], u["_designation"], u["composites"]])
        import collections as _c
        by_match = _c.Counter(u["_match"] for u in updates)
        print(f"{len(updates)} witnesses linked to their composite -> {args.out}")
        for m, n in by_match.most_common():
            print(f"       {n:4}  matched by {m}")
        print(f"  review: {review}")
        if unresolved:
            up = args.out.with_name(args.out.stem + "_unresolved.csv")
            with open(up, "w", encoding="utf-8", newline="") as fh:
                wr = _csv.DictWriter(fh, fieldnames=list(unresolved[0]))
                wr.writeheader(); wr.writerows(unresolved)
            reasons = _c.Counter(u["reason"] for u in unresolved)
            print(f"  {len(unresolved)} left unlinked (no single composite) -> {up}")
            for r_, n in reasons.most_common():
                print(f"       {n:4}  {r_}")
        return 0

    if args.cmd == "epsd2-links":
        import csv as _csv
        from . import epsd2

        cat = (args.catalogue_csv or [DEFAULT_CAT])[0]
        if not Path(cat).exists():
            print(f"error: no catalogue at {cat}. Run `python3 download_all.py` first.",
                  file=sys.stderr)
            return 1
        published, with_text = epsd2.fetch_membership(args.cache)
        if args.with_text_only:
            published = with_text

        # UCSL states which Q is which ETCSL text, and ETCSL itself says which
        # texts have a translation (394 transliterated, 381 translated).
        import re as _re
        q_to_etcsl, translated = {}, set()
        ucsl_dir = args.ucsl or DEFAULT_UCSL
        if Path(ucsl_dir).exists():
            for f_ in sorted(Path(ucsl_dir).glob("Q*.atf")):
                m = _re.search(r"^#etcsl:\s*text-id=(\S+)", f_.read_text(encoding="utf-8", errors="replace"), _re.M)
                if m:
                    tid = m.group(1).strip()
                    q_to_etcsl[f_.stem] = tid[2:] if tid.startswith("c.") else tid
        tdir = Path(args.etcsl).parent / "translations"
        if tdir.exists():
            translated = {p_.stem[2:] for p_ in tdir.glob("t.*.xml")}

        rows, skipped = epsd2.literary_links(
            Path(cat), published, with_text, q_to_etcsl, translated
        )
        if not rows:
            print("nothing to add: every published composite already carries the link")
            return 0

        args.out.parent.mkdir(parents=True, exist_ok=True)
        upload = ["artifact_id", "external_resources", "external_resources_key"]
        with open(args.out, "w", encoding="utf-8", newline="") as fh:
            w = _csv.DictWriter(fh, fieldnames=upload, extrasaction="ignore")
            w.writeheader()
            w.writerows(rows)
        review = args.out.with_name(args.out.stem + "_review.csv")
        with open(review, "w", encoding="utf-8", newline="") as fh:
            w = _csv.writer(fh)
            w.writerow(["artifact_id", "composite_no", "etcsl_id", "changed",
                        "designation", "epsd2_has_text",
                        "external_resources", "external_resources_key"])
            for r_ in rows:
                w.writerow([r_["artifact_id"], r_["_composite_no"], r_["_etcsl_id"],
                            r_["_changed"], r_["_designation"], r_["_has_text"],
                            r_["external_resources"], r_["external_resources_key"]])
        shared = epsd2.shared_qs(rows)
        n_text = sum(1 for r_ in rows if r_["_has_text"] == "yes")
        print(f"epsd2/literary publishes {len(published)} Q-numbers")
        print(f"  {len(rows)} CDLI composites to link -> {args.out}")
        print(f"       {n_text} have an ePSD2 edition; {len(rows)-n_text} are catalogue-only")
        for tag, label in (("epsd2_added", "ePSD2 link added"),
                           ("etcsl_link_added", "ETCSL link added (was only on the exemplars)"),
                           ("etcsl_key_fixed", "ETCSL key corrected to the true id")):
            n = sum(1 for r_ in rows if tag in r_["_changed"])
            if n:
                print(f"       {n:4}  {label}")
        print(f"  review: {review}")
        if skipped:
            sp = args.out.with_name(args.out.stem + "_skipped.csv")
            with open(sp, "w", encoding="utf-8", newline="") as fh:
                w = _csv.DictWriter(fh, fieldnames=list(skipped[0]))
                w.writeheader(); w.writerows(skipped)
            print(f"  {len(skipped)} skipped (carry a Q but are not composites) -> {sp}")
        if shared:
            print(f"  {len(shared)} Q-numbers are claimed by more than one composite "
                  f"(CDLI data question, linked anyway):")
            for q, who in list(shared.items())[:6]:
                print(f"      {q}: " + "; ".join(f"P{a.zfill(6)} {d[:34]}" for a, d in who))
        print()
        print("  NOTE: create the external resource in CDLI first --")
        print("        Abbrev 'ePSD2, Literary', Base Url "
              "https://oracc.museum.upenn.edu/epsd2/literary/")
        return 0

    # run
    xw = Crosswalk.load(args.crosswalk) if args.crosswalk else _crosswalk(args)
    if not len(xw):
        print("warning: empty crosswalk; no text can be matched to CDLI", file=sys.stderr)

    local = args.local_atf or ([DEFAULT_ATF] if DEFAULT_ATF.exists() else [])
    if not local:
        print(
            f"error: no ATF dump at {DEFAULT_ATF}.\n"
            "Download the full CDLI dump first:  python3 download_all.py",
            file=sys.stderr,
        )
        return 1
    client = CDLIClient(cache_dir=args.cache, local_exports=local)

    try:
        converter = ATF2Conll.locate(venv=HERE / ".venv")
    except ConverterError as e:
        print(f"warning: {e}", file=sys.stderr)
        converter = None

    merger = None
    if not args.no_merge:
        # Cloning/compiling can fail in ways beyond MergeError (git, javac,
        # permissions). None of them should lose the conversion work, so the
        # run continues without reconciliation and says so.
        try:
            merger = ConllMerge(home=args.conll_merge).ensure()
        except Exception as e:  # noqa: BLE001
            print(f"warning: conll-merge unavailable, skipping merge: {e}", file=sys.stderr)

    pipe = Pipeline(
        etcsl_dir=args.etcsl,
        out_dir=args.out,
        crosswalk=xw,
        client=client,
        converter=converter,
        merger=merger,
        surface=args.surface,
    )
    pipe.run(limit=args.limit, only=args.only)
    csv_path, _ = pipe.write_report()

    print(f"\n{len(pipe.results)} texts")
    for status, n in sorted(pipe.summary().items(), key=lambda kv: -kv[1]):
        print(f"  {status:16} {n}")
    print(f"report: {csv_path}")
    return 0
