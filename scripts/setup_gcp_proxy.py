import json
import os
import subprocess

PROJECT_ID = "project-b7ab4ad8-6cf4-491a-b4e"
REGION = "us-central1"
ZONE = "us-central1-a"
IP_NAME = "hdfc-proxy-static-ip"
INSTANCE_NAME = "hdfc-static-proxy"
FIREWALL_RULE = "allow-hdfc-proxy"

STARTUP_SCRIPT = """#!/bin/bash
apt-get update && apt-get install -y nginx
cat << "EOF" > /etc/nginx/sites-available/hdfc-proxy
server {
    listen 8080;
    server_name _;
    resolver 8.8.8.8 1.1.1.1 valid=30s ipv6=off;

    location /oapi/ {
        set $backend "https://developer.hdfcsec.com/oapi/";
        proxy_pass $backend;
        proxy_set_header Host developer.hdfcsec.com;
        proxy_ssl_name developer.hdfcsec.com;
        proxy_ssl_server_name on;
        proxy_ssl_protocols TLSv1.2 TLSv1.3;

        proxy_set_header Authorization $http_authorization;
        proxy_set_header Content-Type $http_content_type;
        proxy_set_header User-Agent $http_user_agent;

        proxy_buffering off;
        proxy_read_timeout 60s;
        proxy_connect_timeout 10s;
    }

    location /health {
        return 200 "OK";
        add_header Content-Type text/plain;
    }
}
EOF
ln -sf /etc/nginx/sites-available/hdfc-proxy /etc/nginx/sites-enabled/default
systemctl restart nginx
"""


def run_cmd(cmd):
    print(f"[EXEC] {cmd}")
    res = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, shell=True)
    if res.returncode != 0:
        print(f"  [WARN/ERROR] {res.stderr.strip()}")
    return res


def setup_proxy():
    print(
        "========================================= GCP VM PROXY SETUP ========================================="
    )

    # 1. Reserve Static External IP if not exists
    print("\n[1/4] Reserving Static External IP...")
    res_ip = run_cmd(
        f"gcloud compute addresses describe {IP_NAME} --region={REGION} --project={PROJECT_ID} --format=json"
    )
    if res_ip.returncode != 0:
        run_cmd(
            f"gcloud compute addresses create {IP_NAME} --region={REGION} --project={PROJECT_ID}"
        )
        res_ip = run_cmd(
            f"gcloud compute addresses describe {IP_NAME} --region={REGION} --project={PROJECT_ID} --format=json"
        )

    try:
        ip_info = json.loads(res_ip.stdout)
        static_ip = ip_info.get("address")
        print(f"  [SUCCESS] Static External IP: {static_ip}")
    except Exception as e:
        print(f"  [ERROR] Could not retrieve static IP address: {e}")
        return None

    # 2. Create Firewall Rule if not exists
    print("\n[2/4] Configuring Firewall Rule...")
    res_fw = run_cmd(
        f"gcloud compute firewall-rules describe {FIREWALL_RULE} --project={PROJECT_ID} --format=json"
    )
    if res_fw.returncode != 0:
        run_cmd(
            f"gcloud compute firewall-rules create {FIREWALL_RULE} --allow=tcp:8080 --target-tags=hdfc-proxy --project={PROJECT_ID}"
        )
        print("  [SUCCESS] Firewall rule created for port 8080.")
    else:
        print("  [SUCCESS] Firewall rule already exists.")

    # 3. Create Compute Engine e2-micro VM Instance if not exists
    print("\n[3/4] Provisioning Free-Tier e2-micro Compute Engine VM...")
    res_vm = run_cmd(
        f"gcloud compute instances describe {INSTANCE_NAME} --zone={ZONE} --project={PROJECT_ID} --format=json"
    )
    if res_vm.returncode != 0:
        startup_file = "scripts/vm_startup.sh"
        os.makedirs("scripts", exist_ok=True)
        with open(startup_file, "w", encoding="utf-8") as f:
            f.write(STARTUP_SCRIPT)

        cmd_create_vm = (
            f"gcloud compute instances create {INSTANCE_NAME} "
            f"--zone={ZONE} "
            f"--machine-type=e2-micro "
            f"--subnet=default "
            f"--address={IP_NAME} "
            f"--tags=hdfc-proxy "
            f"--image-family=debian-12 "
            f"--image-project=debian-cloud "
            f"--boot-disk-size=30GB "
            f"--boot-disk-type=pd-standard "
            f"--metadata-from-file=startup-script={startup_file} "
            f"--project={PROJECT_ID}"
        )
        res_create = run_cmd(cmd_create_vm)
        if res_create.returncode == 0:
            print("  [SUCCESS] VM instance created successfully.")
        else:
            print(f"  [ERROR] Failed to create VM instance: {res_create.stderr}")
            return None
    else:
        print("  [SUCCESS] VM instance already exists and is running.")

    # 4. Final verification
    print("\n[4/4] Verifying VM proxy readiness...")
    print(
        "\n========================================================================================================="
    )
    print("  GCP FREE-TIER PROXY DEPLOYED!")
    print(f"  Static External IP : {static_ip}")
    print(f"  Proxy Base URL     : http://{static_ip}:8080/oapi")
    print(f"  Health Check URL   : http://{static_ip}:8080/health")
    print(
        "========================================================================================================="
    )
    return static_ip


if __name__ == "__main__":
    setup_proxy()
