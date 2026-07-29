"""
Tests for etcsl2conll. Stdlib unittest, no network, no fixtures to download.

    python3 -m unittest discover -s tests -v

The transliteration and broken-token cases are here because both were real bugs:
entity resolution alone left forms as `jectug2`/`gal-ce3`, which aligned against
nothing, and the &X; entity resolves to lowercase `x`, which an uppercase-only
broken-token check missed.
"""

from __future__ import annotations

import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from etcsl2conll import conll
from etcsl2conll.crosswalk import Crosswalk, Entry, normalise_key, pnum
from etcsl2conll.entities import EntityResolver
from etcsl2conll.etcsl import ETCSLParser
from etcsl2conll.pipeline import merge_stats
from etcsl2conll.translit import Transliterator


class TestEntities(unittest.TestCase):
    def setUp(self):
        self.r = EntityResolver()

    def test_determinatives(self):
        self.assertEqual(self.r.resolve("iri&ki;"), "iri{ki}")
        self.assertEqual(self.r.resolve("&d;en-ki"), "{d}en-ki")
        self.assertEqual(self.r.resolve("&jic;gu-za"), "{gesz}gu-za")
        self.assertEqual(self.r.resolve("&ku6;"), "{ku6}")

    def test_letters(self):
        self.assertEqual(self.r.resolve("&c;u"), "szu")
        self.assertEqual(self.r.resolve("&s;e"), "s,e")

    def test_xml_builtins_survive(self):
        self.assertEqual(self.r.resolve("a &amp; b", xml_safe=True), "a &amp; b")

    def test_unknown_is_tracked_not_guessed(self):
        out = self.r.resolve("&nosuchentity;")
        self.assertEqual(out, "&nosuchentity;")
        self.assertIn("nosuchentity", self.r.unknown)

    def test_latin1_entities_resolve(self):
        self.assertEqual(self.r.resolve("R&ouml;mer"), "Römer")


class TestTransliterator(unittest.TestCase):
    def setUp(self):
        self.t = Transliterator()

    def test_etcsl_ascii_to_cdli(self):
        # ETCSL spells s^ as c and j~ as j; CDLI spells them sz and g.
        self.assertEqual(self.t.to_cdli("jectug2-ga-ni"), "gesztug2-ga-ni")
        self.assertEqual(self.t.to_cdli("gal-ce3"), "gal-sze3")
        self.assertEqual(self.t.to_cdli("dijir"), "digir")

    def test_determinatives_are_left_alone(self):
        # Already CDLI-spelled by entity resolution; must not be re-transcoded.
        self.assertEqual(self.t.to_cdli("{gesz}gu-za"), "{gesz}gu-za")
        self.assertEqual(self.t.to_cdli("{muszen}"), "{muszen}")

    def test_transcodes_outside_but_not_inside_braces(self):
        self.assertEqual(self.t.to_cdli("{gesz}ce3"), "{gesz}sze3")

    def test_idempotent_on_cdli_text(self):
        self.assertEqual(self.t.to_cdli("szu-na"), "szu-na")


ETCSL_SAMPLE = textwrap.dedent(
    """\
    <TEI.2 id="c.9.9.9">
    <teiHeader lang="eng"><fileDesc><titleStmt>
    <title>Test text -- a composite transliteration</title>
    </titleStmt></fileDesc></teiHeader>
    <text lang="sux"><body>
    <l n="1" id="c999.1">
    <w form="iri&ki;" lemma="iri" pos="N" label="town" det="&ki;">iri&ki;</w>
    <w form="&d;en-ki" lemma="en-ki" pos="N" type="DN" label="Enki" det="&d;">&d;en-ki</w>
    <w form="jectug2-ga-ni" lemma="jectug" pos="N" label="ear">jectug2-ga-ni</w>
    <w form="X" lemma="X" label="X">X</w>
    <w form="&X;" lemma="&X;" label="&X;">&X;</w>
    </l>
    </body></text>
    </TEI.2>
    """
)


class TestETCSLParser(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.path = Path(self.tmp.name) / "c.9.9.9.xml"
        self.path.write_text(ETCSL_SAMPLE, encoding="cp1252")
        self.comp = ETCSLParser().parse(self.path)

    def tearDown(self):
        self.tmp.cleanup()

    def test_identity(self):
        self.assertEqual(self.comp.etcsl_id, "c.9.9.9")
        # CDLI stores the key without the leading "c." (base_url ends in text=c.)
        self.assertEqual(self.comp.etcsl_key, "9.9.9")
        self.assertIn("Test text", self.comp.title)

    def test_forms_are_cdli_spelled(self):
        forms = [w.form for w in self.comp.lines[0].words]
        self.assertEqual(forms[:3], ["iri{ki}", "{d}en-ki", "gesztu2-ga-ni"])  # readings.csv: gesztug2 -> gesztu2

    def test_name_type_becomes_xpostag(self):
        enki = self.comp.lines[0].words[1]
        self.assertEqual(enki.xpostag, "DN")   # not the bare pos "N"
        self.assertEqual(enki.segm, "en-ki[Enki]")

    def test_label_spaces_become_underscores(self):
        iri = self.comp.lines[0].words[0]
        self.assertEqual(iri.segm, "iri[town]")

    def test_broken_tokens_both_spellings(self):
        # literal X, and the &X; entity which resolves to lowercase x
        for w in self.comp.lines[0].words[3:5]:
            self.assertTrue(w.is_broken, w.form)
            self.assertEqual(w.segm, "_[_]")   # DB/MTAAC damaged convention
            self.assertEqual(w.xpostag, "_")
            self.assertEqual(w.form, "x")

    def test_original_spelling_kept_in_misc(self):
        doc = self.comp.to_conll()
        row = [t for t in doc.tokens if t.form == "gesztu2-ga-ni"][0]
        self.assertIn("ETCSLForm=jectug2-ga-ni", row.misc)

    def test_conll_shape(self):
        doc = self.comp.to_conll()
        self.assertEqual(doc.tokens[0].id, "1.1")
        self.assertEqual([], doc.check_unique_ids())
        text = doc.to_text()
        self.assertTrue(text.startswith("#new_text=c.9.9.9"))
        self.assertIn(conll.HEADER, text)

    def test_surface_prefix(self):
        self.assertEqual(self.comp.to_conll(surface="o").tokens[0].id, "o.1.1")


class TestConll(unittest.TestCase):
    def test_ragged_rows_are_padded(self):
        # atf2conll emits a 7-column header but only ID+FORM; CoNLLAlign needs
        # a fixed column count.
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "P1.conll"
            p.write_text("#new_text=P1\n" + conll.HEADER + "\no.1.1\tudu\n", encoding="utf-8")
            doc = conll.read(p)
        self.assertEqual(doc.text_id, "P1")
        self.assertEqual(len(doc.tokens), 1)
        self.assertEqual(doc.tokens[0].to_row().split("\t"), ["o.1.1", "udu", "_", "_", "_", "_", "_"])

    def test_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            doc = conll.Document("P2", [conll.Token("o.1.1", "udu", "udu[sheep]", "N")])
            back = conll.read(doc.write(Path(tmp) / "P2.conll"))
        self.assertEqual(back.tokens[0].segm, "udu[sheep]")


class TestCrosswalk(unittest.TestCase):
    def test_key_and_pnum_normalisation(self):
        self.assertEqual(normalise_key("c.1.1.1"), "1.1.1")
        self.assertEqual(normalise_key("1.1.1"), "1.1.1")
        self.assertEqual(pnum("229306"), "P229306")
        self.assertEqual(pnum("P229306"), "P229306")
        self.assertEqual(pnum("Q000041"), "Q000041")

    def test_leading_zero_keys_are_restored(self):
        # CDLI stores the 0.x.y catalogue texts with the leading zero lost.
        self.assertEqual(normalise_key(".2.1"), "0.2.1")
        self.assertEqual(normalise_key("c.0.2.1"), "0.2.1")
        self.assertEqual(normalise_key(".2.1"), normalise_key("c.0.2.1"))

    COLS = [
        "artifact_id", "designation", "composite_no", "composites",
        "external_resources", "external_resources_key",
    ]

    def _catalogue(self, tmp: str, **over) -> Path:
        """A catalogue with the exemplar AND the composite artifact it names.

        Both rows are needed: the composite row is what maps Q000041 to the
        P-number that actually has ATF.
        """
        exemplar = {
            "artifact_id": "229306",
            "designation": "CDLI Literary 000796, ex. 093",
            "composite_no": "",
            "composites": "Q000041",
            "external_resources": "ETCSL transliterations; ETCSL translations; Penn",
            "external_resources_key": "6.1.2; 6.1.2; 587973",
        }
        exemplar.update(over)
        composite = {
            "artifact_id": "468903",
            "designation": "CDLI Literary 000041 composite",
            "composite_no": "Q000041",
            "composites": "",
            "external_resources": "",
            "external_resources_key": "",
        }
        p = Path(tmp) / "cdli_cat.csv"
        with open(p, "w", encoding="utf-8", newline="") as fh:
            w = __import__("csv").DictWriter(fh, fieldnames=self.COLS)
            w.writeheader()
            w.writerow(composite)
            w.writerow(exemplar)
        return p

    def test_parallel_lists_zip_positionally(self):
        with tempfile.TemporaryDirectory() as tmp:
            xw = Crosswalk.from_catalogue(self._catalogue(tmp))
        self.assertEqual(len(xw), 1)                       # only the transliterations link
        self.assertEqual(xw.lookup("c.6.1.2")[0].artifact, "P229306")

    def test_q_number_resolves_to_composite_artifact(self):
        # Q000041 is only a label; P468903 is what has ATF.
        with tempfile.TemporaryDirectory() as tmp:
            xw = Crosswalk.from_catalogue(self._catalogue(tmp))
        self.assertEqual(xw.q2p["Q000041"], "P468903")
        self.assertEqual(xw.lookup("6.1.2")[0].composite_nos, ["Q000041"])

    def test_targets_are_composites_only_never_exemplars(self):
        # ETCSL has no witnesses, so an exemplar is never a merge target.
        with tempfile.TemporaryDirectory() as tmp:
            xw = Crosswalk.from_catalogue(self._catalogue(tmp))
        self.assertEqual(xw.targets("6.1.2"), ["P468903"])
        self.assertNotIn("P229306", xw.targets("6.1.2"))
        self.assertEqual(xw.exemplars("6.1.2"), ["P229306"])

    def test_no_composite_means_no_target(self):
        with tempfile.TemporaryDirectory() as tmp:
            xw = Crosswalk.from_catalogue(self._catalogue(tmp, composites=""))
        self.assertEqual(xw.targets("6.1.2"), [])
        self.assertEqual(xw.exemplars("6.1.2"), ["P229306"])   # reported, not merged

    def test_misaligned_lists_are_skipped_not_guessed(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = self._catalogue(tmp, external_resources_key="6.1.2")   # 3 names, 1 key
            xw = Crosswalk.from_catalogue(path)
        self.assertEqual(len(xw), 0)

    def test_save_load_roundtrip(self):
        with tempfile.TemporaryDirectory() as tmp:
            xw = Crosswalk.from_catalogue(self._catalogue(tmp))
            back = Crosswalk.load(xw.save(Path(tmp) / "xw.csv"))
        self.assertEqual(back.targets("6.1.2"), ["P468903"])
        self.assertEqual(back.composite_nos_for("6.1.2"), ["Q000041"])

    def test_from_api_records_nested_and_flat(self):
        # Real API shape: the fetchable id is composites[].composite.id, not
        # composite_no. Both the full resource name and the abbrev must match.
        nested = {
            "id": 229306, "designation": "d",
            "composites": [{"composite_no": "Q000041", "composite": {"id": 468903}}],
            "artifacts_external_resources": [
                {"external_resource_key": "6.1.2",
                 "external_resource": {
                     "external_resource":
                         "The Electronic Text Corpus of Sumerian Literature transliterations"}},
            ],
        }
        flat = {
            "id": 229307, "designation": "d", "composites": [],
            "external_resources": [
                {"external_resource_key": "6.1.3",
                 "external_resource": "ETCSL transliterations"},
            ],
        }
        xw = Crosswalk.from_api_records([nested, flat])
        self.assertEqual(xw.targets("6.1.2"), ["P468903"])   # composite, not Q, not exemplar
        self.assertEqual(xw.exemplars("6.1.2"), ["P229306"])
        self.assertEqual(xw.targets("6.1.3"), [])            # no composite -> no target


class TestLossyKeys(unittest.TestCase):
    def test_lossy_key_reproduces_cdli_mangling(self):
        from etcsl2conll.crosswalk import lossy_key
        # CDLI generated external_resource_key by deleting every "0".
        self.assertEqual(lossy_key("c.4.80.02"), "4.8.2")
        self.assertEqual(lossy_key("c.4.08.10"), "4.8.1")
        self.assertEqual(lossy_key("c.1.04.01"), "1.4.1")

    def test_collisions_are_detected(self):
        from etcsl2conll.crosswalk import ambiguous_lossy_keys
        amb = ambiguous_lossy_keys(["c.4.80.2", "c.4.08.02", "c.1.1.1"])
        self.assertEqual(amb, {"4.8.2"})       # the two collide, 1.1.1 does not

    def test_ambiguous_key_is_refused_not_guessed(self):
        xw = Crosswalk()
        xw.add(Entry(etcsl_key="4.8.2", artifact="P1", composites=["P9"]))
        xw.set_ambiguity(["c.4.80.2", "c.4.08.02"])
        # exact match still resolves
        self.assertEqual(xw.resolve_key("c.4.8.2"), ("4.8.2", "exact"))
        # but a text reaching it only via the lossy transform is refused
        self.assertEqual(xw.resolve_key("c.4.80.2"), (None, "ambiguous"))
        self.assertEqual(xw.targets("c.4.80.2"), [])

    def test_unambiguous_lossy_fallback_is_used(self):
        # Needs a *trailing* zero: leading zeros are already handled exactly by
        # normalise_key, so only 4.08.10 -> 4.8.1 requires the lossy transform.
        xw = Crosswalk()
        xw.add(Entry(etcsl_key="4.8.1", artifact="P1", composites=["P9"]))
        xw.set_ambiguity(["c.4.08.10"])         # only one text maps here
        self.assertEqual(xw.resolve_key("c.4.08.10"), ("4.8.1", "lossy"))
        self.assertEqual(xw.targets("c.4.08.10"), ["P9"])

    def test_leading_zeros_resolve_exactly_without_lossy_fallback(self):
        xw = Crosswalk()
        xw.add(Entry(etcsl_key="4.7.2", artifact="P1", composites=["P9"]))
        xw.set_ambiguity(["c.4.07.2"])
        self.assertEqual(xw.resolve_key("c.4.07.2"), ("4.7.2", "exact"))


class TestRecords(unittest.TestCase):
    def test_etcsl_exact_ref_is_the_code_alone(self):
        # The title lives in `designation`; repeating it in the ref is what let
        # the two drift apart on existing records.
        from etcsl2conll.records import Proposal
        p = Proposal(etcsl_id="c.0.2.01", title="OB catalogue from Nibru (N2)",
                     reason="r", needs="catalogue+atf")
        row = p.catalogue_row(["publications_exact_ref", "publications_key"])
        self.assertEqual(row["publications_exact_ref"], "0.2.01")
        self.assertEqual(row["publications_key"], "BlackETCSL")

    def test_padded_key_matches_cdli_genres_comment(self):
        from etcsl2conll.records import padded_key
        self.assertEqual(padded_key("c.1.4.1"), "1.04.01")
        self.assertEqual(padded_key("c.4.80.2"), "4.80.02")
        self.assertEqual(padded_key("c.1.8.1.3a"), "1.08.01.03a")

    def test_short_title_strips_boilerplate(self):
        from etcsl2conll.records import short_title
        self.assertEqual(
            short_title("Inana's descent -- a composite transliteration"),
            "Inana's descent",
        )

    COLS = ["artifact_id", "composite_no", "designation", "genres", "period",
            "provenience", "languages", "external_resources_key", "genres_comment"]

    def test_no_identifier_is_invented(self):
        from etcsl2conll.records import ASSIGNED_BY_CDLI, Proposal
        p = Proposal(etcsl_id="c.6.1.7", title="Proverbs: collection 7 -- a composite transliteration",
                     reason="r", needs="catalogue+atf")
        row = p.catalogue_row(self.COLS)
        for f in ASSIGNED_BY_CDLI:
            self.assertEqual(row[f], "", f)
        # no UCSL Q -> composite_no and designation stay blank, never invented
        self.assertEqual(row["composite_no"], "")
        self.assertEqual(row["designation"], "")

    def test_ucsl_q_is_adopted_not_invented(self):
        from etcsl2conll.records import Proposal
        p = Proposal(etcsl_id="c.0.1.1", title="Ur III catalogue from Nibru (N1)",
                     reason="r", needs="catalogue+atf", composite_no="Q000319")
        p.inherited = {"genres": "Literary"}
        row = p.catalogue_row(self.COLS)
        self.assertEqual(row["composite_no"], "Q000319")
        # designation follows CDLI's own pattern from the adopted Q
        self.assertEqual(
            row["designation"],
            "CDLI Literary 000319 (Ur III catalogue from Nibru (N1)) composite",
        )
        self.assertEqual(row["artifact_id"], "")   # still CDLI's to mint

    def test_designation_series_is_not_the_genre(self):
        # CDLI's designation series is a fixed vocabulary (Literary/Lexical/
        # Seals); proverbs are "CDLI Literary ..." even though their genre field
        # is "Wisdom or proverb".
        from etcsl2conll.records import Proposal
        p = Proposal(etcsl_id="c.6.1.1", title="Proverbs: collection 1",
                     reason="r", needs="catalogue+atf", composite_no="Q000795")
        p.inherited = {"genres": "Wisdom or proverb"}
        row = p.catalogue_row(self.COLS)
        self.assertEqual(row["genres"], "Wisdom or proverb")
        self.assertEqual(
            row["designation"], "CDLI Literary 000795 (Proverbs: collection 1) composite"
        )
        self.assertNotIn("Wisdom", row["designation"])

    def test_metadata_inherited_not_defaulted(self):
        from etcsl2conll.records import Proposal
        cols = ["genres", "period", "provenience", "languages"]
        p = Proposal(etcsl_id="c.6.1.7", title="t", reason="r", needs="catalogue+atf")
        # period: no evidence -> simply blank, never guessed
        self.assertEqual(p.catalogue_row(cols)["period"], "")
        # evidence -> inherited verbatim
        p.inherited = {"genres": "Wisdom or proverb", "period": "OB"}
        row = p.catalogue_row(cols)
        self.assertEqual(row["genres"], "Wisdom or proverb")
        self.assertEqual(row["period"], "OB")
        self.assertEqual(row["languages"], "Sumerian")

    def test_composites_carry_no_provenience(self):
        # A composite is a composition, not an object: it has no findspot.
        from etcsl2conll.records import INHERITED, Proposal
        self.assertNotIn("provenience", INHERITED)
        p = Proposal(etcsl_id="c.1.1.1", title="t", reason="r", needs="catalogue+atf")
        p.inherited = {"period": "OB", "genres": "Literary", "provenience": "Nippur"}
        self.assertEqual(p.catalogue_row(["provenience", "genres"])["provenience"], "")

    def test_unsure_genre_falls_back_to_parent(self):
        # Literary is the root of the genre tree these texts live in
        # (Wisdom or proverb -> Literary), so it generalises rather than guesses.
        from etcsl2conll.records import GENRE_FALLBACK, Proposal
        self.assertEqual(GENRE_FALLBACK, "Literary")
        p = Proposal(etcsl_id="c.6.2.5", title="t", reason="r", needs="catalogue+atf")
        p.inherited = {"period": "OB", "genres": ""}      # empty or tied vote
        self.assertTrue(p.genre_is_fallback)
        self.assertEqual(p.catalogue_row(["genres"])["genres"], "Literary")
        # a real vote is never overridden
        p.inherited = {"period": "OB", "genres": "Wisdom or proverb"}
        self.assertFalse(p.genre_is_fallback)
        self.assertEqual(p.catalogue_row(["genres"])["genres"], "Wisdom or proverb")

    def _cat(self, tmp, rows):
        cat = Path(tmp) / "cat.csv"
        with open(cat, "w", encoding="utf-8", newline="") as fh:
            w = __import__("csv").writer(fh)
            w.writerow(["artifact_id", "period", "genres", "provenience"])
            w.writerows(rows)
        return cat

    def test_inherit_from_exemplars_takes_modal_value(self):
        from etcsl2conll.records import inherit_from_exemplars
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._cat(tmp, [
                ["000001", "OB", "Wisdom or proverb", ""],
                ["000002", "OB", "Wisdom or proverb", ""],
                ["000003", "OB", "Literary", ""],       # minority, must lose
            ])
            got = inherit_from_exemplars(cat, {"6.1.1": ["P000001", "P000002", "P000003"]})
        self.assertEqual(got["6.1.1"]["genres"], "Wisdom or proverb")
        self.assertIn("genres=2/3", got["6.1.1"]["_votes"])

    def test_a_composition_gets_exactly_one_genre(self):
        # Exemplars may carry several genres (one tablet, mixed content); the
        # composition may not. Votes are counted per genre, not per string.
        from etcsl2conll.records import inherit_from_exemplars
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._cat(tmp, [
                ["000001", "OB", "Mathematical; Wisdom or proverb", ""],
                ["000002", "OB", "Wisdom or proverb", ""],
            ])
            got = inherit_from_exemplars(cat, {"6.1.1": ["P000001", "P000002"]})
        self.assertEqual(got["6.1.1"]["genres"], "Wisdom or proverb")
        self.assertNotIn(";", got["6.1.1"]["genres"])

    def test_tied_vote_is_not_decided_by_dict_order(self):
        # A lone exemplar catalogued "Literary; Wisdom or proverb" votes once for
        # each: a tie is not evidence, so the vote resolves to nothing and says so.
        from etcsl2conll.records import Proposal, inherit_from_exemplars
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._cat(tmp, [["000001", "OB", "Literary; Wisdom or proverb", "Nippur"]])
            got = inherit_from_exemplars(cat, {"6.2.5": ["P000001"]})
        self.assertEqual(got["6.2.5"]["genres"], "")
        self.assertIn("tied", got["6.2.5"]["_votes"])
        self.assertEqual(got["6.2.5"]["period"], "OB")        # untied fields survive
        # ... and the record then generalises to the parent genre rather than
        # picking a side or blocking on a human.
        p = Proposal(etcsl_id="c.6.2.5", title="t", reason="r", needs="catalogue+atf")
        p.inherited = got["6.2.5"]
        self.assertTrue(p.genre_is_fallback)
        self.assertEqual(p.genres, "Literary")

    def test_tied_period_is_left_blank(self):
        # No generalisation exists for period: OB vs Neo-Assyrian cannot be
        # resolved by picking a broader value, so it is simply left blank -- a
        # normal state for a composite, not something to chase.
        from etcsl2conll.records import Proposal, inherit_from_exemplars
        with tempfile.TemporaryDirectory() as tmp:
            cat = self._cat(tmp, [
                ["000001", "Old Babylonian", "Literary", ""],
                ["000002", "Neo-Assyrian", "Literary", ""],
            ])
            got = inherit_from_exemplars(cat, {"4.26.1": ["P000001", "P000002"]})
        self.assertEqual(got["4.26.1"]["period"], "")
        self.assertIn("tied", got["4.26.1"]["_votes"])   # still visible as evidence
        p = Proposal(etcsl_id="c.4.26.1", title="t", reason="r", needs="catalogue+atf")
        p.inherited = got["4.26.1"]
        self.assertEqual(p.catalogue_row(["period"])["period"], "")


class TestMergeStats(unittest.TestCase):
    def test_counts_retok_and_annotation(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.conll"
            p.write_text(
                "#new_text=P1\n"
                # 7 base cols, then ETCSL ID, SEGM, XPOSTAG, HEAD, DEPREL, MISC
                "o.1.1\tszu\t_\t_\t_\t_\t_\t1.3\tszu[hand]\tN\t_\t_\t_\n"
                "o.1.2\t...\t_\t_\t_\t_\t_\t?\t?\t?\t?\t?\t?\n"
                "?\t*RETOK*-an\t?\t?\t?\t?\t?\t1.1\tan[heaven]\tN\t_\t_\t_\n",
                encoding="utf-8",
            )
            rows, retok, annotated = merge_stats(p)
        self.assertEqual((rows, retok, annotated), (2, 1, 1))


if __name__ == "__main__":
    unittest.main()


class TestEpsd2Links(unittest.TestCase):
    def test_append_preserves_existing_links(self):
        from etcsl2conll.epsd2 import append_resource
        n, k = append_resource("ETCSL transliterations; Penn", "6.1.01; 587973",
                               "ePSD2, Literary", "Q000795")
        self.assertEqual(n, "ETCSL transliterations; Penn; ePSD2, Literary")
        self.assertEqual(k, "6.1.01; 587973; Q000795")

    def test_append_to_an_empty_list(self):
        from etcsl2conll.epsd2 import append_resource
        self.assertEqual(append_resource("", "", "ePSD2, Literary", "Q1"),
                         ("ePSD2, Literary", "Q1"))

    def test_exemplars_carrying_a_q_are_not_linked(self):
        # CDLI has exemplars with composite_no set (P280313 "…ex. NNN" carries
        # Q000334, which the real composite also has). A composition-level link
        # must not land on a tablet.
        from etcsl2conll.epsd2 import is_composite, literary_links
        self.assertTrue(is_composite({"artifact_comments": "composite text"}))
        self.assertFalse(is_composite({"artifact_comments": ""}))
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp) / "c.csv"
            cols = ["artifact_id", "designation", "composite_no", "artifact_comments",
                    "external_resources", "external_resources_key"]
            with open(cat, "w", encoding="utf-8", newline="") as fh:
                w = __import__("csv").DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerow({"artifact_id": "469516", "designation": "… composite",
                            "composite_no": "Q000334", "artifact_comments": "composite text",
                            "external_resources": "", "external_resources_key": ""})
                w.writerow({"artifact_id": "280313", "designation": "…, ex. NNN",
                            "composite_no": "Q000334", "artifact_comments": "",
                            "external_resources": "", "external_resources_key": ""})
            rows, skipped = literary_links(cat, {"Q000334"}, {"Q000334"})
        self.assertEqual([r["artifact_id"] for r in rows], ["469516"])
        self.assertEqual([s["artifact_id"] for s in skipped], ["280313"])

    def test_already_linked_is_a_no_op(self):
        from etcsl2conll.epsd2 import literary_links
        with tempfile.TemporaryDirectory() as tmp:
            cat = Path(tmp) / "c.csv"
            cols = ["artifact_id", "composite_no", "artifact_comments",
                    "external_resources", "external_resources_key"]
            with open(cat, "w", encoding="utf-8", newline="") as fh:
                w = __import__("csv").DictWriter(fh, fieldnames=cols)
                w.writeheader()
                w.writerow({"artifact_id": "1", "composite_no": "Q000795",
                            "artifact_comments": "composite text",
                            "external_resources": "ePSD2, Literary",
                            "external_resources_key": "Q000795"})
            rows, _ = literary_links(cat, {"Q000795"}, {"Q000795"})
        self.assertEqual(rows, [])

    def test_shared_q_is_reported(self):
        from etcsl2conll.epsd2 import shared_qs
        rows = [{"_composite_no": "Q000404", "artifact_id": "1", "_designation": "Shulgi L"},
                {"_composite_no": "Q000404", "artifact_id": "2", "_designation": "Shulgi M"},
                {"_composite_no": "Q000795", "artifact_id": "3", "_designation": "Proverbs 1"}]
        self.assertEqual(list(shared_qs(rows)), ["Q000404"])


class TestTranslations(unittest.TestCase):
    XML = textwrap.dedent("""\
        <TEI.2 id="t.9.9.9">
        <teiHeader lang="eng"><fileDesc><titleStmt>
        <title>Test text -- an English translation</title>
        </titleStmt></fileDesc></teiHeader>
        <text lang="eng"><body>
        <p id="t999.p1" n="1-4" corresp="c999.1">Pure is <w type="GN">Dilmun</w> land.
        <q who="a" toWhom="b">I am the eye disease.</q></p>
        <note id="t999.n1" lang="eng" target="t999.v1">Editorial note.</note>
        <p id="t999.p2" n="5" corresp="c999.5">One line, &X;&X; broken.
        <gap extent="3 lines missing"/></p>
        </body></text></TEI.2>
        """)

    def parse(self):
        from etcsl2conll.translations import TranslationParser
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "t.9.9.9.xml"
            p.write_text(self.XML, encoding="cp1252")
            return TranslationParser().parse(p)

    def test_paragraphs_and_ranges(self):
        tr = self.parse()
        self.assertEqual(tr.composite_id, "c.9.9.9")
        self.assertEqual(len(tr.paragraphs), 2)
        p1, p2 = tr.paragraphs
        self.assertEqual((p1.start, p1.end, p1.is_range), ("1", "4", True))
        self.assertEqual((p2.start, p2.end, p2.is_range), ("5", "5", False))

    def test_prose_rendering(self):
        tr = self.parse()
        p1, p2 = tr.paragraphs
        self.assertEqual(p1.text, "Pure is Dilmun land. I am the eye disease.")
        self.assertEqual(p2.text, "One line, …… broken. (3 lines missing)")

    def test_notes_are_skipped(self):
        tr = self.parse()
        self.assertNotIn("Editorial", " ".join(p.text for p in tr.paragraphs))

    def test_inject_atf(self):
        from etcsl2conll.translations import inject_atf
        tr = self.parse()
        atf = "&Q000001 = test\n@object composite text\n@surface a\n1. iri kug\n2. e-ne\n5. an-zag\n"
        new, unmatched = inject_atf(atf, tr)
        lines = new.splitlines()
        self.assertEqual(lines[4], "#tr.en: (1-4) Pure is Dilmun land. I am the eye disease.")
        self.assertEqual(lines[7], "#tr.en: One line, …… broken. (3 lines missing)")
        self.assertEqual(unmatched, [])

    def test_inject_atf_reports_unmatched(self):
        from etcsl2conll.translations import inject_atf
        tr = self.parse()
        _, unmatched = inject_atf("1. iri kug\n", tr)
        self.assertEqual([p.n for p in unmatched], ["5"])

    def test_sentence_breaks_in_conll(self):
        parser = ETCSLParser()
        xml = ('<TEI.2 id="c.9.9.9"><text lang="sux"><body>'
               '<l n="1" id="c999.1"><w form="iri" lemma="iri" pos="N">iri</w></l>'
               '<l n="5" id="c999.5"><w form="an" lemma="an" pos="N">an</w></l>'
               '</body></text></TEI.2>')
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.9.9.9.xml"
            p.write_text(xml, encoding="cp1252")
            comp = parser.parse(p)
        from etcsl2conll.sentences import segment_composite
        segs = segment_composite(comp, self.parse())
        doc = comp.to_conll(segments=segs)
        self.assertTrue(doc.breaks[0][0].startswith("# sent_id=t999.p1"))
        self.assertEqual(doc.breaks[1], ["# sent_id=t999.p2", "# sent_lines=5"])
        text = doc.to_text()
        self.assertIn("# sent_id=t999.p2\n# sent_lines=5\n5.1\tan", text)


class TestSentences(unittest.TestCase):
    def test_split_plain(self):
        from etcsl2conll.sentences import split_sentences
        self.assertEqual(
            split_sentences("Pure is Dilmun. Virginal is Dilmun land. Pristine!"),
            ["Pure is Dilmun.", "Virginal is Dilmun land.", "Pristine!"])

    def test_split_protects_uncertainty_and_abbrevs(self):
        from etcsl2conll.sentences import split_sentences
        self.assertEqual(
            split_sentences("Like fine (?) oil she gave birth. Cf. the parallel."),
            ["Like fine (?) oil she gave birth.", "Cf. the parallel."])
        self.assertEqual(len(split_sentences("From the standing vessels (?) on Ezen's (?) shore, waters ran.")), 1)

    def test_split_quotes(self):
        from etcsl2conll.sentences import split_sentences
        s = split_sentences('No headache said there: "I am the headache." No old woman was there.')
        self.assertEqual(len(s), 2)
        self.assertTrue(s[0].endswith('headache."'))

    def test_split_ellipsis_start(self):
        from etcsl2conll.sentences import split_sentences
        self.assertEqual(len(split_sentences("He built the house. …… of the Land.")), 2)

    def _comp(self, n_lines, verb_final_at=()):
        from etcsl2conll.etcsl import Composite, Line, Word
        comp = Composite(etcsl_id="c.9.9.9")
        for i in range(1, n_lines + 1):
            pos = "V" if i in verb_final_at else "N"
            comp.lines.append(Line(n=str(i), id=f"c999.{i}",
                                   words=[Word(form=f"w{i}", lemma=f"w{i}", pos=pos)]))
        return comp

    def _tr(self, n, text):
        from etcsl2conll.translations import Translation, Paragraph
        return Translation(etcsl_id="t.9.9.9",
                           paragraphs=[Paragraph(id="t999.p1", n=n, text=text)])

    def test_boundary_snaps_to_verb_final_line(self):
        from etcsl2conll.sentences import segment_composite
        comp = self._comp(6, verb_final_at=(2, 6))
        # two sentences of equal weight; proportional split is after line 3,
        # the verb-final line 2 wins within the window
        segs = segment_composite(comp, self._tr("1-6", "One two three four. Five six seven eight."))
        self.assertEqual(len(segs), 2)
        self.assertEqual([l.n for l in segs[0].lines], ["1", "2"])
        self.assertEqual([l.n for l in segs[1].lines], ["3", "4", "5", "6"])
        self.assertEqual(segs[0].sid, "t999.p1.s1")

    def test_more_sentences_than_lines_merge(self):
        from etcsl2conll.sentences import segment_composite
        comp = self._comp(2)
        segs = segment_composite(comp, self._tr("1-2", "One. Two. Three. Four."))
        self.assertEqual(len(segs), 2)
        self.assertEqual(sum(len(s.lines) for s in segs), 2)

    def test_single_sentence_keeps_paragraph_id(self):
        from etcsl2conll.sentences import segment_composite
        comp = self._comp(3)
        segs = segment_composite(comp, self._tr("1-3", "Just one sentence here."))
        self.assertEqual(len(segs), 1)
        self.assertEqual(segs[0].sid, "t999.p1")
        self.assertEqual(segs[0].n, "1-3")

    def test_inject_atf_segments_single_line_only(self):
        from etcsl2conll.sentences import segment_composite
        from etcsl2conll.translations import inject_atf_segments
        comp = self._comp(4, verb_final_at=(2, 4))
        segs = segment_composite(comp, self._tr("1-4", "First half done. Second half done."))
        atf = "1. w1\n2. w2\n3. w3\n4. w4\n"
        new, unmatched = inject_atf_segments(atf, segs)
        # both sentences span two lines: neither is placed, none "unmatched"
        self.assertNotIn("#tr.en", new)
        self.assertEqual(unmatched, [])


class TestAnchorFallback(unittest.TestCase):
    MERGED = ("#new_text=P1\n# ID\tFORM\tSEGM\tXPOSTAG\tHEAD\tDEPREL\tMISC\n"
              "a.5.1\tw1\t_\t_\t_\t_\t_\t1.1\tw1[x]\tN\t_\t_\tETCSLLine=c999.1\n"
              "a.6.1\tw2\t_\t_\t_\t_\t_\t2.1\tw2[x]\tN\t_\t_\tETCSLLine=c999.2\n"
              "a.7.1\t*RETOK*-w3\t_\t_\t_\t_\t_\t3.1\tw3[x]\tN\t_\t_\tETCSLLine=c999.3\n")

    def test_merged_line_map(self):
        from etcsl2conll.translations import merged_line_map
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "m.conll"
            p.write_text(self.MERGED)
            m = merged_line_map(p)
        self.assertEqual(m, {"c999.1": "5", "c999.2": "6"})

    def test_inject_with_line_map(self):
        from etcsl2conll.etcsl import Composite, Line, Word
        from etcsl2conll.sentences import Segment
        from etcsl2conll.translations import Paragraph, inject_atf_segments
        line = Line(n="1", id="c999.1", words=[Word(form="w1", lemma="w1", pos="N")])
        seg = Segment(sid="t999.p1", par=Paragraph(id="t999.p1", n="1"),
                      text="Hello.", lines=[line])
        atf = "5. w1\n6. w2\n"
        new, unmatched = inject_atf_segments(atf, [seg])   # ETCSL label 1 not in ATF
        self.assertEqual(unmatched, [seg])
        new, unmatched = inject_atf_segments(atf, [seg], line_map={"c999.1": "5"})
        self.assertEqual(unmatched, [])
        self.assertEqual(new.splitlines()[1], "#tr.en: Hello.")


class TestBoundMorph(unittest.TestCase):
    def test_labels(self):
        from etcsl2conll.morph import BoundMapper
        m = BoundMapper()
        self.assertEqual(m.labels("L,ece"), ["TERM"])
        self.assertEqual(m.labels("L,ak.e"), ["GEN", "ERG"])
        self.assertEqual(m.labels("V.m:L"), ["VEN"])
        self.assertIsNone(m.labels("L,zzz"))
        self.assertEqual(m.unknown, {"zzz": 1})
        self.assertIsNone(m.labels("L"))

    def test_xpostag_enriched(self):
        parser = ETCSLParser()
        xml = ('<TEI.2 id="c.9.9.9"><text lang="sux"><body>'
               '<l n="1" id="c999.1">'
               '<w form="an-zag-ce3" lemma="an-zag" pos="N" bound="L,ece">an-zag-ce3</w>'
               '<w form="e2" lemma="e2" pos="N" bound="L,qq">e2</w></l>'
               '</body></text></TEI.2>')
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.9.9.9.xml"
            p.write_text(xml, encoding="cp1252")
            doc = parser.parse(p).to_conll()
        self.assertEqual(doc.tokens[0].xpostag, "N")
        self.assertIn("Bound=L,ece", doc.tokens[0].misc)
        self.assertIn("Morph=TERM", doc.tokens[0].misc)
        self.assertEqual(doc.tokens[1].xpostag, "N")       # unmapped code: untouched
        self.assertIn("Bound=L,qq", doc.tokens[1].misc)


class TestReadings(unittest.TestCase):
    def test_form_normalised_lemma_untouched(self):
        from etcsl2conll.translit import Transliterator
        tl = Transliterator()
        self.assertEqual(tl.normalize_form("kug-kug-ga-am3"), "ku3-ku3-ga-am3")
        self.assertEqual(tl.normalize_form("dug4-ga"), "du11-ga")
        self.assertEqual(tl.normalize_form("lugal-e"), "lugal-e")
        self.assertEqual(tl.to_cdli("kug"), "kug")   # lemma path: no reading change


class TestExport(unittest.TestCase):
    MERGED = ("#new_text=P1\tc.9.9.9\n"
              "# ID\tFORM\tSEGM\tXPOSTAG\tHEAD\tDEPREL\tMISC\n"
              "# sent_id=t999.p1.s1\n# sent_lines=1-2\n"
              "a.1.1\tu4\t_\t_\t_\t_\t_\t1.1\tud[day]\tN\t_\t_\tETCSLLine=c999.1\n"
              "a.1.2\t*RETOK*-x\t_\t_\t_\t_\t_\t1.2\tx[y]\tN\t_\t_\tETCSLLine=c999.1\n"
              "a.2.1\tku3\t_\t_\t_\t_\t_\t2.1\tkug[pure]\tAJ\t_\t_\tETCSLLine=c999.2\n")

    def run_export(self, **kw):
        from etcsl2conll.export import merged_to_cdli_conll
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "m.conll"
            m.write_text(self.MERGED)
            path, dropped = merged_to_cdli_conll(m, "P469670", Path(tmp), **kw)
            return path.read_text(), dropped

    def test_seven_columns_p_named(self):
        text, dropped = self.run_export()
        lines = text.splitlines()
        self.assertEqual(lines[0], "#new_text=P469670")
        self.assertEqual(dropped, 1)
        rows = [l for l in lines if l and not l.startswith("#")]
        self.assertEqual(rows[0].split("\t"),
                         ["a.1.1", "u4", "ud[day]", "N", "_", "_", "ETCSLLine=c999.1"])
        self.assertTrue(all(len(r.split("\t")) == 7 for r in rows))

    def test_sent_comments_pass_through_or_strip(self):
        text, _ = self.run_export()
        self.assertIn("# sent_id=t999.p1.s1", text)
        text, _ = self.run_export(strip_comments=True)
        self.assertNotIn("sent_id", text)


class TestGudeaSplit(unittest.TestCase):
    def test_split_on_real_corpus(self):
        from pathlib import Path as P
        from etcsl2conll.export import gudea_refs, split_gudea, gudea_atf, gudea_conll
        src = P("data/ota/extracted/etcsl/transliterations/c.2.1.7.xml")
        if not src.exists():
            self.skipTest("OTA corpus not present")
        comp = ETCSLParser().parse(src)
        refs = gudea_refs(src)
        cyls, full = split_gudea(comp, refs)
        (na, a), (nb, b) = cyls
        self.assertEqual((na, nb), ("A", "B"))
        self.assertEqual(len(a) + len(b), len(comp.lines))
        self.assertTrue(full[a[0].id].startswith("A1."))
        self.assertTrue(full[b[0].id].startswith("B1."))
        atf = gudea_atf("B", b, full, "Gudea Cylinder B composite")
        self.assertIn("@object cylinder", atf)
        self.assertIn("@column 24", atf)
        doc = gudea_conll("B", b, full, comp)
        self.assertTrue(doc.tokens[0].id.startswith("a.1.1."))
        self.assertIn("CylRef=B1.1", doc.tokens[0].misc)


class TestLemmaMap(unittest.TestCase):
    def test_epsd2_segm_and_name_gw_1(self):
        from etcsl2conll.lemmas import LemmaMapper
        m = LemmaMapper()
        segm, epsd2 = m.lookup("en-lil2", "Enlil", "DN")
        self.assertEqual(segm, "Enlil[1]")
        self.assertTrue(epsd2.startswith("Enlil[1]"))
        segm, _ = m.lookup("ka", "mouth", "N")
        self.assertEqual(segm, "kag[mouth]")
        self.assertIsNone(m.lookup("zzz", "nope", "N"))

    def test_to_conll_applies_map(self):
        parser = ETCSLParser()
        xml = ('<TEI.2 id="c.9.9.9"><text lang="sux"><body>'
               '<l n="1" id="c999.1">'
               '<w form="&d;en-lil2" lemma="en-lil2" pos="N" type="DN" label="Enlil" det="&d;">&d;en-lil2</w>'
               '<w form="zzz" lemma="zzz" pos="N" label="nope">zzz</w></l>'
               '</body></text></TEI.2>')
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.9.9.9.xml"
            p.write_text(xml, encoding="cp1252")
            doc = parser.parse(p).to_conll()
        self.assertEqual(doc.tokens[0].segm, "Enlil[1]")
        self.assertIn("ePSD2=Enlil[1]DN", doc.tokens[0].misc)
        self.assertEqual(doc.tokens[1].segm, "zzz[nope]")   # unmapped: ETCSL style kept


class TestDetNameClass(unittest.TestCase):
    def test_divine_determinative_implies_dn(self):
        from etcsl2conll.etcsl import Word
        w = Word(form="{d}ama-{d}inana", lemma="ama-inana", pos="N",
                 label="goddess", det="{d}")
        self.assertEqual(w.xpostag, "DN")
        w2 = Word(form="{d}en-ki", lemma="en-ki", pos="N", type="DN",
                  label="Enki", det="{d}")
        self.assertEqual(w2.xpostag, "DN")     # explicit type still wins
        w3 = Word(form="iri{ki}", lemma="iri", pos="N", label="town", det="{ki}")
        self.assertEqual(w3.xpostag, "N")      # only {d} implies a name class


class TestLabelDigraphs(unittest.TestCase):
    def test_title_case_sz(self):
        from etcsl2conll.etcsl import _fix_label
        self.assertEqual(_fix_label("SZulgi"), "Szulgi")
        self.assertEqual(_fix_label("SZu-Suen"), "Szu-Suen")
        self.assertEqual(_fix_label("SZA.GAN"), "SZA.GAN")
        self.assertEqual(_fix_label("SZE"), "SZE")


class TestNoQuestionMarks(unittest.TestCase):
    def test_uncertain_gloss_becomes_underscore(self):
        from etcsl2conll.etcsl import Word
        self.assertEqual(Word(form="a", lemma="ada", label="contest?").segm, "ada[_]")
        self.assertEqual(Word(form="a", lemma="a", label="water").segm, "a[water]")

    def test_lemma_map_has_no_question_marks(self):
        from etcsl2conll.lemmas import load_lemma_map
        bad = [(k, v[0]) for k, v in load_lemma_map().items() if "?" in v[0]]
        self.assertEqual(bad, [])


class TestExportFillers(unittest.TestCase):
    def test_conllalign_question_mark_filler_normalised(self):
        from etcsl2conll.export import merged_to_cdli_conll
        merged = ("#new_text=P1\n"
                  "a.1.1\tw1\t_\t_\t_\t_\t_\t1.1\t?\t?\t_\t_\t?\n")
        with tempfile.TemporaryDirectory() as tmp:
            m = Path(tmp) / "m.conll"
            m.write_text(merged)
            path, _ = merged_to_cdli_conll(m, "P1", Path(tmp))
            row = [l for l in path.read_text().splitlines() if l.startswith("a.")][0]
        self.assertEqual(row.split("\t")[2:], ["_", "_", "_", "_", "_"])


class TestReorderAndNonGlosses(unittest.TestCase):
    def test_tr_en_after_witness_links(self):
        from etcsl2conll.etcsl import Line, Word
        from etcsl2conll.sentences import Segment
        from etcsl2conll.translations import Paragraph, inject_atf_segments
        line = Line(n="1", id="c999.1", words=[Word(form="w1", lemma="w1", pos="N")])
        seg = Segment(sid="t999.p1", par=Paragraph(id="t999.p1", n="1"),
                      text="Hello.", lines=[line])
        atf = "1. w1\n>>Q000001 001\n2. w2\n"
        new, _ = inject_atf_segments(atf, [seg])
        self.assertEqual(new.splitlines(), ["1. w1", ">>Q000001 001", "#tr.en: Hello.", "2. w2"])

    def test_non_glosses_become_underscore(self):
        from etcsl2conll.etcsl import Word
        self.assertEqual(Word(form="a", lemma="nam-UG", label="meaning unknown").segm, "nam-UG[_]")
        self.assertEqual(Word(form="a", lemma="b", label="unclear").segm, "b[_]")


class TestDamageAndGaps(unittest.TestCase):
    XML = ('<TEI.2 id="c.9.9.9"><text lang="sux"><body>'
           '<l n="1" id="c999.1">'
           '<w form="tu-uk-ri" lemma="tu-uk-ri" pos="N">tu-<damage/>uk-ri<damageEnd/></w>'
           '<w form="kur" lemma="kur" pos="N">kur</w></l>'
           '<gap extent="3 lines missing"/>'
           '<l n="5" id="c999.5"><w form="an" lemma="an" pos="N">an</w></l>'
           '</body></text></TEI.2>')

    def parse(self):
        with tempfile.TemporaryDirectory() as tmp:
            p = Path(tmp) / "c.9.9.9.xml"
            p.write_text(self.XML, encoding="cp1252")
            return ETCSLParser().parse(p)

    def test_damage_marks_components(self):
        comp = self.parse()
        w = comp.lines[0].words[0]
        self.assertEqual(w.atf_form, "tu-uk#-ri#")
        self.assertEqual(comp.lines[0].words[1].atf_form, "kur")

    def test_gap_recorded_and_rendered(self):
        from etcsl2conll.records import composite_atf
        comp = self.parse()
        self.assertEqual(comp.gaps, {1: "3 lines missing"})
        atf = composite_atf(comp)
        lines = atf.splitlines()
        i = lines.index("$ 3 lines missing")
        self.assertTrue(lines[i - 1].startswith("1. "))
        self.assertTrue(lines[i + 1].startswith("5. "))

    def test_damaged_in_misc(self):
        doc = self.parse().to_conll()
        self.assertIn("Damaged=uk,ri", doc.tokens[0].misc)
