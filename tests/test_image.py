"""The image: the embeddings index is built in a build stage (executive-regulatory-frameworks#483, corpus-toolkit#256).

Adapted from corpus-template's tests/test_image.py (corpus-template#57), the file the other corpora
copied. Stdlib only: `python3 -m unittest discover -s tests -p test_image.py` runs it, and so does
the gate registered for it in tests/gates.py (this repo's tests ARE its gates). One test runs the
Dockerfile's `sed`, and one asks `git check-ignore`.

These read the Dockerfile and the config as text. Nothing here builds an image; the proof that
the lines work is a real `docker build`, recorded in the pull request that introduced them.
"""
import json
import re
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def dockerfile_stages():
    """{stage name or index: [instruction, ...]}: comments dropped, continuations joined,
    in the order Docker applies them."""
    text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
    text = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
    text = re.sub(r"\\\n", "", text)
    stages, current = {}, None
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        m = re.match(r"(?i)FROM\s+\S+(?:\s+AS\s+(\S+))?$", line)
        if m:
            current = m.group(1) or str(len(stages))
            stages[current] = []
        elif current is not None:
            stages[current].append(line)
    return stages


def final_stage():
    return list(dockerfile_stages().values())[-1]


def corpus_yml():
    return (ROOT / "_meta" / "corpus.yml").read_text(encoding="utf-8")


class SemanticModelPin(unittest.TestCase):
    def test_config_names_backend_model_and_a_commit(self):
        cfg = corpus_yml()
        self.assertRegex(cfg, r'(?m)^  semantic_backend: "model2vec"')
        self.assertRegex(cfg, r'(?m)^  semantic_model: "minishlab/potion-retrieval-32M"')
        self.assertRegex(cfg, r'(?m)^  semantic_model_revision: "[0-9a-f]{40}"')

    def test_manifest_agrees_with_config(self):
        manifest = json.loads(
            (ROOT / "_meta" / "semantic-model.manifest.json").read_text(encoding="utf-8"))
        cfg = corpus_yml()
        self.assertIn(f'semantic_model: "{manifest["model"]}"', cfg)
        self.assertIn(f'semantic_model_revision: "{manifest["revision"]}"', cfg)
        self.assertTrue(manifest["files"])
        for name, rec in manifest["files"].items():
            self.assertRegex(rec["sha256"], r"^[0-9a-f]{64}$", name)
            self.assertGreater(rec["size"], 0, name)


class IndexIsBuiltInAStage(unittest.TestCase):
    def test_two_stages_the_first_named_embeddings(self):
        stages = dockerfile_stages()
        self.assertEqual(len(stages), 2)
        self.assertEqual(list(stages)[0], "embeddings")

    def test_stage_one_fetches_the_pinned_model_then_builds_the_index(self):
        run = [i for i in dockerfile_stages()["embeddings"] if i.upper().startswith("RUN ")]
        fetch = [n for n, i in enumerate(run) if "corpus-fetch-semantic-model --dest /model" in i]
        build = [n for n, i in enumerate(run) if "corpus-build-semantic-index" in i]
        self.assertEqual(len(fetch), 1)
        self.assertEqual(len(build), 1)
        self.assertLess(fetch[0], build[0])
        self.assertIn("--model-path /model", run[build[0]])
        self.assertIn("--out /embeddings", run[build[0]])
        self.assertIn("--config _meta/corpus.yml", run[build[0]])

    def test_the_fetch_precedes_the_whole_tree_copy(self):
        # So the 131 MB fetch is cached until corpus.yml or the manifest changes, not rerun
        # on every content change.
        ins = dockerfile_stages()["embeddings"]
        fetch = next(n for n, i in enumerate(ins) if "corpus-fetch-semantic-model" in i)
        copy_all = next(n for n, i in enumerate(ins) if re.match(r"(?i)COPY\s+\.\s+\.", i))
        self.assertLess(fetch, copy_all)
        manifest_copy = [i for i in ins[:fetch] if "semantic-model.manifest.json" in i]
        self.assertTrue(manifest_copy, "the manifest must be copied before the fetch")

    def test_the_build_stage_installs_the_semantic_build_extra(self):
        installs = [i for i in dockerfile_stages()["embeddings"] if "pip install" in i]
        self.assertTrue(any("semantic-build" in i for i in installs))


class FinalImageHoldsOnlyTheIndex(unittest.TestCase):
    def test_final_stage_copies_only_embeddings_from_stage_one(self):
        copies = [i for i in final_stage() if re.match(r"(?i)COPY\s+--from=", i)]
        self.assertEqual(len(copies), 1, copies)
        self.assertRegex(copies[0], r"--from=embeddings\s+/embeddings\s+/embeddings$")

    def test_final_stage_sets_the_index_location(self):
        env = " ".join(i for i in final_stage() if i.upper().startswith("ENV "))
        self.assertIn("CORPUS_EMBEDDINGS_DIR=/embeddings", env)
        self.assertIn("CORPUS_SEMANTIC_DIR=/embeddings", env)

    def test_final_stage_has_neither_model_nor_the_build_extra(self):
        body = "\n".join(final_stage())
        self.assertNotIn("semantic-build", body)
        self.assertNotIn("model2vec", body)
        self.assertNotIn("corpus-fetch-semantic-model", body)
        self.assertNotIn("/model", body)

    def test_the_build_fails_unless_the_index_covers_every_document(self):
        # corpus-template#55: "the built image contains an index whose document count equals
        # the corpus's". Checked at build time, in the final stage, against the copied index.
        body = "\n".join(final_stage())
        self.assertIn("/embeddings/meta.json", body)
        self.assertIn("n_documents", body)
        self.assertIn("build_index", body)
        self.assertRegex(body, r"assert\s+n\s*==\s*m")

    def test_the_fts_index_step_and_the_serving_command_remain(self):
        body = "\n".join(final_stage())
        self.assertIn("ensure_index()", body)
        self.assertIn("import corpus_toolkit.mcp.server", body)
        self.assertIn("corpus-mcp-serve --help", body)
        self.assertTrue(any(i.startswith("CMD ") for i in final_stage()))
        self.assertIn("pip install --no-cache-dir -r requirements.txt", body)


class OneToolkitPinSite(unittest.TestCase):
    # The org Renovate preset moves `corpus-toolkit @ git+...@vX.Y.Z` in requirements*.txt and
    # workflows, and does NOT look in a Dockerfile: a version written there would be left behind
    # by the next release.
    PIN = re.compile(r"corpus-toolkit(?:\[[^\]]*\])? @ git\+https://github\.com/OregonAI/corpus-toolkit@(v\d+\.\d+\.\d+)")

    def test_requirements_carries_exactly_one_pin(self):
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        self.assertEqual(len(self.PIN.findall(reqs)), 1)

    def test_dockerfile_names_no_toolkit_version(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        self.assertEqual(self.PIN.findall(text), [])
        self.assertNotRegex(text, r"corpus-toolkit(\[[^\]]*\])?\s*@")
        self.assertNotRegex(text, r"OregonAI/corpus-toolkit@")
        self.assertNotRegex(text, r"corpus-toolkit(\[[^\]]*\])?==")
        self.assertNotRegex(text, r"@v\d+\.\d+")

    def test_stage_one_install_is_derived_from_requirements(self):
        step = next(i for i in dockerfile_stages()["embeddings"] if "semantic-build" in i)
        self.assertIn("requirements.txt", step)
        # Anchored on the ` @`, so a hand-edited line yields an empty requirement and pip fails.
        self.assertIn(r"\] @", step)
        # Run the derivation itself: swap `pip install --no-cache-dir` for `printf %s` and read
        # what pip would be handed.
        shell = re.sub(r"^RUN\s+pip install --no-cache-dir\s+", "printf %s ", step)
        self.assertNotEqual(shell, step)
        out = subprocess.run(shell, shell=True, cwd=ROOT, capture_output=True, text=True)
        self.assertEqual(out.returncode, 0, out.stderr)
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        tag = self.PIN.search(reqs).group(1)
        self.assertEqual(
            out.stdout,
            f"corpus-toolkit[semantic-build] @ git+https://github.com/OregonAI/corpus-toolkit@{tag}")


class TheOldIndexToolchainIsGone(unittest.TestCase):
    # #483 / #485: the image builds its index with the toolkit's static-model builder and queries
    # are encoded by the shared encoder, so the repo-local bge-m3 builder and the packages only it
    # needed (torch, sentence-transformers) must not come back.
    def test_the_repo_local_builder_and_its_requirements_are_deleted(self):
        self.assertFalse((ROOT / "src" / "build_embeddings.py").exists())
        self.assertFalse((ROOT / "requirements-embeddings.txt").exists())

    def test_serving_requirements_do_not_install_torch_or_sentence_transformers(self):
        reqs = (ROOT / "requirements.txt").read_text(encoding="utf-8")
        lines = [ln.split("#")[0].strip().lower() for ln in reqs.splitlines()]
        for ln in lines:
            self.assertNotRegex(ln, r"^(torch|sentence[-_]transformers)\b", ln)
            self.assertNotIn("download.pytorch.org", ln)

    def test_dockerfile_never_reads_requirements_embeddings(self):
        text = (ROOT / "Dockerfile").read_text(encoding="utf-8")
        code = "\n".join(ln for ln in text.splitlines() if not ln.lstrip().startswith("#"))
        self.assertNotIn("requirements-embeddings", code)

    def test_nothing_that_runs_imports_them(self):
        pat = re.compile(r"^\s*(import|from)\s+(torch|sentence_transformers)\b", re.M)
        for folder in ("src", "tests"):
            for f in (ROOT / folder).rglob("*.py"):
                self.assertIsNone(pat.search(f.read_text(encoding="utf-8")), f.name)

    def test_the_gate_list_does_not_name_the_removed_builder(self):
        gates = (ROOT / "tests" / "gates.py").read_text(encoding="utf-8")
        self.assertNotIn("build_embeddings", gates)


class LocalIndexIsNeverShipped(unittest.TestCase):
    # A copied-in index would be one the image did not build from its own content; a populated
    # folder that git does not ignore would make `git status` dirty and void the content record.
    def test_dockerignore_lists_the_local_index(self):
        lines = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()
        self.assertIn("_meta/embeddings/", [ln.strip() for ln in lines])

    def test_git_ignores_every_file_of_a_local_index(self):
        # `.gitignore` here is `_meta/embeddings/*`, not the folder line the other corpora carry,
        # so ask git.
        for name in ("meta.json", "vectors.i8.npy", "chunks.jsonl"):
            p = subprocess.run(["git", "check-ignore", "-q", f"_meta/embeddings/{name}"], cwd=ROOT)
            self.assertEqual(p.returncode, 0, f"_meta/embeddings/{name} is not ignored by git")


class TheTopicMapIsRetired(unittest.TestCase):
    """Owner decision 2026-12-14 (#483): the semantic topic map and its UMAP projection are gone."""
    GONE = ("_meta/embeddings/projection.2d.json", "src/build_topic_projection.py",
            "src/build_topic_map.py", "viz/topic-map.html")

    def test_the_files_are_gone(self):
        for rel in self.GONE:
            self.assertFalse((ROOT / rel).exists(), rel)

    def test_the_site_build_does_not_list_the_page(self):
        import importlib.util
        spec = importlib.util.spec_from_file_location("build_site", ROOT / "src" / "build_site.py")
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        self.assertNotIn("topic-map.html", [v[1] for v in mod.VIZZES])

    def test_the_gate_list_does_not_name_the_gate(self):
        gates = (ROOT / "tests" / "gates.py").read_text(encoding="utf-8")
        self.assertNotIn("topic map", gates.lower())
        self.assertNotIn("build_topic_map", gates)

    def test_nothing_refers_to_the_removed_modules_or_page(self):
        pat = re.compile(r"build_topic_map|build_topic_projection|topic-map\.html|projection\.2d")
        tracked = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True,
                                 check=True).stdout.splitlines()
        for rel in tracked:
            if rel in ("CHANGELOG.md", "tests/test_image.py") or not (ROOT / rel).is_file():
                continue
            try:
                text = (ROOT / rel).read_text(encoding="utf-8")
            except UnicodeDecodeError:
                continue
            self.assertIsNone(pat.search(text), rel)

    def test_the_bulletin_workflow_does_not_say_requirements_pull_torch(self):
        text = (ROOT / ".github" / "workflows" / "bulletin-report.yml").read_text(encoding="utf-8")
        self.assertNotIn("pulls torch", text)


class TheDocumentFloorStillHolds(unittest.TestCase):
    def test_min_docs_is_still_declared(self):
        self.assertIn("ENV MIN_DOCS=", "\n".join(final_stage()))


if __name__ == "__main__":
    unittest.main()
