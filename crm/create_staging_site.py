"""Create the empty, isolated CRM Staging site noninteractively.

Run once inside a one-off Staging backend with generated secrets supplied by
Compose --env-from-file. This script refuses existing sites and never imports data.
"""
import os
from pathlib import Path

import frappe
from frappe.installer import _new_site

SITE = "crm-staging.local"
SITES = Path("/home/frappe/frappe-bench/sites")


def main():
    assert SITE not in {"crm.snapp-pay.local", "localhost"}, "Staging-only site name required"
    assert not (SITES / SITE).exists(), "Staging site already exists; refusing to overwrite it"
    required = ("MYSQL_ROOT_PASSWORD", "ADMIN_PASSWORD")
    for name in required:
        value = os.environ.get(name, "")
        assert len(value) >= 24 and not value.startswith("replace-"), f"Missing generated {name}"
    os.chdir(SITES)
    frappe.init(site=SITE, sites_path=str(SITES), new_site=True)
    _new_site(
        None,
        SITE,
        db_root_password=os.environ["MYSQL_ROOT_PASSWORD"],
        admin_password=os.environ["ADMIN_PASSWORD"],
        install_apps=["crm"],
        db_host="db",
        db_port=3306,
        db_type="mariadb",
        # One-off installers have ephemeral IPs; backend/test containers must
        # use the same generated DB account on the private Staging network.
        mariadb_user_host_login_scope="%",
    )
    print({"site": SITE, "database": "isolated Staging", "imported_data": False})


if __name__ == "__main__":
    main()
