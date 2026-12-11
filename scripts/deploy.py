#!/usr/bin/env python3
"""Cloudflare Workers Static Assets へ public/ をデプロイする。

認証は Muse の Cloudflare connector（/opt/hatch/bin/cloudflare）経由。
APIトークン等の認証情報はこのスクリプトにもファイルにも一切書かない。
手順（公式 Direct Uploads 方式）:
  1. POST /accounts/{id}/workers/scripts/concrete-resort/assets-upload-session（manifest登録）
  2. POST /accounts/{id}/workers/assets/upload?base64=true（bucketごとに、セッションJWTをBearerに）
  3. PUT  /accounts/{id}/workers/scripts/concrete-resort（metadataにassets.jwt=完了トークン）
  4. POST /accounts/{id}/workers/scripts/concrete-resort/subdomain（workers.dev有効化）
使い方: python3 scripts/deploy.py   （事前に generate.py / validate.py を実行すること）
"""
import base64
import gzip
import hashlib
import json
import mimetypes
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
PUBLIC = ROOT / "public"
WORKER_NAME = "concrete-resort"
COMPATIBILITY_DATE = "2026-12-01"
CLOUDFLARE_CLI = "/opt/hatch/bin/cloudflare"

CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".xml": "application/xml; charset=utf-8",
    ".txt": "text/plain; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".webp": "image/webp",
    ".ico": "image/x-icon",
}


def build_payload():
    """manifest と hash->(base64本文, content-type) を作る。

    hash は公式サンプルと同じ sha256(base64(content) + 拡張子) の先頭32桁。
    """
    manifest = {}
    files = {}
    for path in sorted(PUBLIC.rglob("*")):
        if not path.is_file():
            continue
        rel = "/" + path.relative_to(PUBLIC).as_posix()
        content = path.read_bytes()
        b64 = base64.b64encode(content).decode()
        ext = path.suffix.lstrip(".")
        digest = hashlib.sha256((b64 + ext).encode()).hexdigest()[:32]
        manifest[rel] = {"hash": digest, "size": len(content)}
        ctype = CONTENT_TYPES.get(path.suffix.lower()) or mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        files[rel] = {"b64": b64, "type": ctype, "hash": digest}
    if not manifest:
        sys.exit("public/ が空です。先に scripts/generate.py を実行してください。")
    return manifest, files


JS_TEMPLATE = r"""
async () => {
  const WORKER = __WORKER_NAME__;
  const manifest = __MANIFEST__;
  const gzB64 = __FILES_GZ_B64__;
  const gzBytes = Uint8Array.from(atob(gzB64), c => c.charCodeAt(0));
  const stream = new Blob([gzBytes]).stream().pipeThrough(new DecompressionStream("gzip"));
  const filesByPath = JSON.parse(await new Response(stream).text());
  const files = {};
  for (const f of Object.values(filesByPath)) files[f.hash] = f;
  // 1. アップロードセッション作成
  const session = await cloudflare.request({
    method: "POST",
    path: `/accounts/${accountId}/workers/scripts/${WORKER}/assets-upload-session`,
    body: { manifest },
  });
  const uploadJwt = session.result.jwt;
  const buckets = session.result.buckets || [];
  let completionJwt = uploadJwt;
  // 2. bucketごとにアップロード（AuthorizationはセッションJWT）
  for (const bucket of buckets) {
    const form = new FormData();
    for (const hash of bucket) {
      const f = files[hash];
      if (!f) throw new Error("bucket hash not in files: " + hash);
      form.append(hash, new Blob([f.b64], { type: f.type }), hash);
    }
    const res = await fetch(
      `https://api.cloudflare.com/client/v4/accounts/${accountId}/workers/assets/upload?base64=true`,
      { method: "POST", headers: { Authorization: `Bearer ${uploadJwt}` }, body: form }
    );
    const data = await res.json().catch(() => ({}));
    if (!res.ok || data.success === false) {
      throw new Error("assets upload failed: HTTP " + res.status + " " + JSON.stringify(data.errors || data).slice(0, 500));
    }
    if (data.result && data.result.jwt) completionJwt = data.result.jwt;
  }
  // 3. Workerバージョン作成＋デプロイ（assets-only、main_moduleなし）
  const metadata = {
    compatibility_date: __COMPATIBILITY_DATE__,
    assets: {
      jwt: completionJwt,
      config: { html_handling: "auto-trailing-slash", not_found_handling: "404-page" },
    },
  };
  const form = new FormData();
  form.append("metadata", new Blob([JSON.stringify(metadata)], { type: "application/json" }));
  const deployed = await cloudflare.request({
    method: "PUT",
    path: `/accounts/${accountId}/workers/scripts/${WORKER}`,
    body: form,
  });
  // 4. workers.devサブドメイン有効化
  let subdomain = null;
  try {
    const sub = await cloudflare.request({
      method: "POST",
      path: `/accounts/${accountId}/workers/scripts/${WORKER}/subdomain`,
      body: { enabled: true, previews_enabled: false },
    });
    subdomain = sub.result;
  } catch (e) {
    subdomain = { error: String(e.message || e) };
  }
  let accountSubdomain = null;
  try {
    const r = await cloudflare.request({ method: "GET", path: `/accounts/${accountId}/workers/subdomain` });
    accountSubdomain = r.result && r.result.subdomain;
  } catch (e) { /* ignore */ }
  return {
    worker: WORKER,
    filesInManifest: Object.keys(manifest).length,
    bucketsUploaded: buckets.length,
    scriptId: deployed.result && deployed.result.id,
    deploymentId: deployed.result && deployed.result.deployment_id,
    subdomainEnabled: subdomain,
    accountSubdomain,
    url: accountSubdomain ? `https://${WORKER}.${accountSubdomain}.workers.dev/` : null,
  };
}
"""


def main():
    manifest, files = build_payload()
    code = (
        JS_TEMPLATE.replace("__WORKER_NAME__", json.dumps(WORKER_NAME))
        .replace("__COMPATIBILITY_DATE__", json.dumps(COMPATIBILITY_DATE))
        .replace("__MANIFEST__", json.dumps(manifest))
        .replace("__FILES_GZ_B64__", json.dumps(base64.b64encode(gzip.compress(json.dumps(files).encode(), 9)).decode()))
    )
    args = json.dumps({"code": code})
    print(f"deploying {len(manifest)} files to Worker '{WORKER_NAME}' via Cloudflare connector...")
    proc = subprocess.run(
        [CLOUDFLARE_CLI, "execute", "--arguments-json", args],
        capture_output=True, text=True,
    )
    sys.stdout.write(proc.stdout)
    sys.stderr.write(proc.stderr)
    if proc.returncode != 0:
        sys.exit(f"cloudflare execute failed (exit {proc.returncode})")
    # 結果JSONの中にエラーが含まれていないか最低限チェック
    if '"isError":true' in proc.stdout or '"is_error":true' in proc.stdout:
        sys.exit("deploy returned an error (see output above)")


if __name__ == "__main__":
    main()
