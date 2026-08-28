import json
import subprocess

PROJECT_ID = "project-b7ab4ad8-6cf4-491a-b4e"


def cleanup_gcr_untagged():
    print(f"=== Cleaning up untagged images in gcr.io for project {PROJECT_ID} ===")
    res = subprocess.run(
        f"gcloud container images list --project={PROJECT_ID} --format=json",
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        shell=True,
    )
    if res.returncode != 0:
        print(f"Failed to list images: {res.stderr}")
        return

    repos = json.loads(res.stdout)
    for repo in repos:
        repo_name = repo.get("name")
        print(f"\nChecking repository: {repo_name}")
        cmd_tags = f'gcloud container images list-tags {repo_name} --filter="-tags:*" --format="get(digest)"'
        res_tags = subprocess.run(
            cmd_tags, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True
        )
        if res_tags.returncode == 0 and res_tags.stdout.strip():
            digests = res_tags.stdout.strip().splitlines()
            print(f"Found {len(digests)} untagged image digests in {repo_name}:")
            for d in digests:
                img_ref = f"{repo_name}@{d.strip()}"
                print(f"  Deleting: {img_ref}")
                subprocess.run(
                    f'gcloud container images delete "{img_ref}" --force-delete-tags --quiet',
                    shell=True,
                )
        else:
            print("  No untagged images found in this repository.")


def cleanup_artifact_registry_untagged():
    print(f"\n=== Cleaning up untagged Artifact Registry images for project {PROJECT_ID} ===")
    repo_path = f"us-central1-docker.pkg.dev/{PROJECT_ID}/cloud-run-source-deploy/ai-stock-api"
    cmd_ar = f'gcloud artifacts docker images list {repo_path} --filter="-tags:*" --format="json"'
    res_ar = subprocess.run(
        cmd_ar, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True
    )
    if res_ar.returncode == 0:
        try:
            items = json.loads(res_ar.stdout)
            print(f"Found {len(items)} untagged Artifact Registry images.")
            for item in items:
                digest = item.get("version")
                if digest:
                    img_name = f"{repo_path}@{digest}"
                    print(f"  Deleting AR image: {img_name}")
                    subprocess.run(
                        f'gcloud artifacts docker images delete "{img_name}" --delete-tags --quiet',
                        shell=True,
                    )
        except Exception as e:
            print(f"Artifact registry error: {e}")


if __name__ == "__main__":
    cleanup_gcr_untagged()
    cleanup_artifact_registry_untagged()
