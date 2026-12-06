from hashlib import sha256
import json

from sbornik.settings import REPO_DIR


def test_pdf_links_use_publisher_and_markdown_requires_verified_bytes(
    client, container, tmp_path
):
    body = b"%PDF-1.6 original source bytes"
    digest = sha256(body).hexdigest()
    name = f"{digest}.pdf"
    uri = f"/api/admin/benchmark-sources/{name}"
    settings = container.settings
    checkpoint = settings.eval_checkpoint_dir
    checkpoint.mkdir()
    sample = REPO_DIR / "eval/checkpoint/directive-pairs-quality.json"
    report = json.loads(sample.read_bytes())
    side = report["cases"][0]["left"]
    remote = "https://example.org/source.pdf#page=12"
    side.update(sha256=digest, url=remote)
    (checkpoint / sample.name).write_text(json.dumps(report))

    def displayed_url():
        metrics = client.get("/api/admin/metrics").json()
        return metrics["benchmarks"][0]["cases"][0]["left"]["url"]

    settings.eval_source_dir = None
    assert client.get(uri).status_code == 404
    assert displayed_url() == remote
    directory = tmp_path / "originals"
    directory.mkdir()
    settings.eval_source_dir = directory
    path = directory / name
    path.write_bytes(body)
    assert client.get(uri).status_code == 404
    assert displayed_url() == remote

    path.write_bytes(b"changed")
    assert client.get(uri).status_code == 404
    assert displayed_url() == remote
    path.unlink()
    outside = tmp_path / "outside.pdf"
    outside.write_bytes(body)
    path.symlink_to(outside)
    assert client.get(uri).status_code == 404
    assert displayed_url() == remote

    markdown = b"# document\n"
    md_name = sha256(markdown).hexdigest() + ".md"
    (directory / md_name).write_bytes(markdown)
    response = client.get(f"/api/admin/benchmark-sources/{md_name}")
    assert response.content == markdown
    assert response.headers["content-type"].startswith("text/plain")
    assert response.headers["x-content-type-options"] == "nosniff"
    assert client.get(uri.replace(".pdf", ".html")).status_code == 404
    md_path = directory / md_name
    md_path.write_bytes(b"changed")
    assert (
        client.get(f"/api/admin/benchmark-sources/{md_name}").status_code
        == 404
    )
    md_path.unlink()
    outside.write_bytes(markdown)
    md_path.symlink_to(outside)
    assert (
        client.get(f"/api/admin/benchmark-sources/{md_name}").status_code
        == 404
    )
