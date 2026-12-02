# SPDX-License-Identifier: GPL-3.0-or-later
import copy
import hashlib
import io
import sys
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
import audit_release as a
import publish_release as p


class AuditTests(unittest.TestCase):
    def test_sensitive_data_is_refused_without_echoing_it(self):
        for value in (("gh" + "p_" + "a" * 32).encode(),
                      ("C:" + "\\Users\\Example\\secret").encode(),
                      ("-----BEGIN " + "PRIVATE KEY-----").encode(),
                      b"https://" + b"example:password@" + b"example.invalid"):
            self.assertTrue(a.scan("tools/example.py", value))

    def test_public_hashes_and_synthetic_source_are_accepted(self):
        self.assertEqual(a.scan("installer/compatibility.json", b'{"sha256":"' + b"f" * 64 + b'"}'), [])

    def test_binary_and_escaping_names_refused(self):
        self.assertIn("binary-or-oversized-source", a.scan("tools/x.py", b"a\0b"))
        self.assertIn("unsafe-path", a.scan("../x", b"text"))


class PublicationTests(unittest.TestCase):
    def setUp(self):
        self.work = tempfile.TemporaryDirectory()
        self.addCleanup(self.work.cleanup)
        self.folder = Path(self.work.name) / "build/release"
        self.folder.mkdir(parents=True)
        self.manifest = {"version": "0.1.2", "source_commit": "a" * 40,
                         "prerelease": False, "make_latest": True}
        self.notes = "Experimental scope; qualification limits remain.\n"
        self.expected, self.content, assets = {}, {}, []
        for name in sorted(p.ASSETS):
            data = name.encode()
            (self.folder / name).write_bytes(data)
            digest = hashlib.sha256(data).hexdigest()
            self.expected[name] = digest
            self.content[name] = data
            assets.append({"name": name, "size": len(data), "digest": "sha256:" + digest,
                           "state": "uploaded", "browser_download_url": "https://github.com/" + p.REPO + "/releases/download/v0.1.2/" + name})
        self.release = {"id": 123, "tag_name": "v0.1.2", "target_commitish": "a" * 40,
                        "body": self.notes, "draft": False, "prerelease": False,
                        "html_url": "https://github.com/" + p.REPO + "/releases/tag/v0.1.2", "assets": assets}

    def test_remote_asset_set_size_digest_and_state_are_required(self):
        p.verify_assets(self.release, self.folder, self.expected)
        broken = []
        missing = copy.deepcopy(self.release)
        missing["assets"].pop()
        broken.append(missing)
        extra = copy.deepcopy(self.release)
        extra["assets"].append(dict(extra["assets"][0], name="unexpected.exe"))
        broken.append(extra)
        for field, value in (("size", 0), ("digest", "sha256:" + "0" * 64), ("state", "starter")):
            modified = copy.deepcopy(self.release)
            modified["assets"][0][field] = value
            broken.append(modified)
        for release in broken:
            with self.subTest(release=release["assets"][0]["name"]), self.assertRaises(ValueError):
                p.verify_assets(release, self.folder, self.expected)

    def test_remote_notes_commit_policy_and_public_state_must_match(self):
        for field, value in (("body", "other notes"), ("target_commitish", "b" * 40),
                             ("tag_name", "v0.1.1"), ("prerelease", True), ("draft", True)):
            with self.subTest(field=field), self.assertRaises(ValueError):
                p.validate_release(dict(self.release, **{field: value}), self.manifest, self.notes, public=True)

    def test_annotated_tag_resolves_to_commit(self):
        with patch.object(p, "api", side_effect=[{"object": {"type": "tag", "sha": "b" * 40}},
                                                  {"object": {"type": "commit", "sha": "a" * 40}}]) as call:
            self.assertEqual(p.tag_commit("synthetic", "v0.1.2"), "a" * 40)
            self.assertEqual(call.call_args_list[1].args[1], "/git/tags/" + "b" * 40)

    def test_wrong_latest_or_tag_fails_before_download(self):
        for tag, latest in (("b" * 40, self.release), ("a" * 40, dict(self.release, id=999))):
            with patch.object(p, "tag_commit", return_value=tag), patch.object(p, "api", return_value=latest), patch.object(p, "urlopen") as download:
                with self.assertRaises(ValueError):
                    p.verify_public("synthetic", self.release, self.manifest, self.folder, self.expected, self.notes)
                download.assert_not_called()

    def test_anonymous_streaming_downloads_and_corruption_refusal(self):
        def download(request, timeout):
            self.assertNotIn("Authorization", request.headers)
            return io.BytesIO(self.content[request.full_url.rsplit("/", 1)[1]])
        with patch.object(p, "tag_commit", return_value="a" * 40), patch.object(p, "api", return_value=self.release), patch.object(p, "urlopen", side_effect=download):
            result = p.verify_public("synthetic", self.release, self.manifest, self.folder, self.expected, self.notes)
            self.assertTrue(result["latest_verified"])
            self.assertEqual(len(result["anonymous_downloads"]), 5)
            self.content["UndeadKnightsSetup.exe"] = b"corrupt"
            with self.assertRaisesRegex(ValueError, "download identity"):
                p.verify_public("synthetic", self.release, self.manifest, self.folder, self.expected, self.notes)

    def test_existing_wrong_tag_refuses_all_remote_mutations(self):
        with patch.object(sys, "argv", ["publish_release.py", "--publish", "--latest"]), patch.object(p, "credential", return_value="synthetic"), patch.object(p, "load_candidate", return_value=(self.manifest, self.expected, self.notes)), patch.object(p, "tag_commit", return_value="b" * 40), patch.object(p, "api") as call:
            with self.assertRaisesRegex(ValueError, "refusing to move"):
                p.main()
            call.assert_not_called()

    def test_publish_explicitly_sets_latest_and_rerun_is_read_only(self):
        for published in (False, True):
            draft = dict(self.release, draft=not published)
            calls = []
            def api(token, path, method="GET", body=None, binary=None):
                calls.append((path, method, body))
                if path.startswith("/releases?"):
                    return [draft]
                return self.release if method == "PATCH" else draft
            with patch.object(p, "ROOT", self.folder.parent.parent), patch.object(sys, "argv", ["publish_release.py", "--publish", "--latest"]), patch.object(p, "credential", return_value="synthetic"), patch.object(p, "load_candidate", return_value=(self.manifest, self.expected, self.notes)), patch.object(p, "tag_commit", return_value="a" * 40), patch.object(p, "api", side_effect=api), patch.object(p, "verify_assets"), patch.object(p, "verify_public", return_value={"verified": True}), patch("builtins.print"):
                p.main()
            mutations = [c for c in calls if c[1] != "GET"]
            if published:
                self.assertEqual(mutations, [])
            else:
                self.assertEqual(mutations, [("/releases/123", "PATCH", {"draft": False, "prerelease": False, "make_latest": "true"})])


if __name__ == "__main__":
    unittest.main()
