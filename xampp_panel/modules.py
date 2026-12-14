"""The three XAMPP services, their ports, process markers and logs."""

import glob
import os
from dataclasses import dataclass

from .system import XAMPP_ROOT


@dataclass
class Module:
    key: str
    name: str
    markers: tuple
    ports: tuple
    start_cmd: str
    stop_cmd: str
    admin: str | None
    config: str | None
    logs: tuple


def build_modules():
    root = XAMPP_ROOT
    return [
        Module(
            "apache", "Apache",
            (os.path.join(root, "bin", "httpd"),),
            (80, 443),
            "startapache", "stopapache",
            "http://127.0.0.1/",
            os.path.join(root, "etc", "httpd.conf"),
            (
                os.path.join(root, "logs", "error_log"),
                os.path.join(root, "logs", "access_log"),
            ),
        ),
        Module(
            "mysql", "MySQL",
            (
                os.path.join(root, "sbin", "mariadbd"),
                os.path.join(root, "sbin", "mysqld"),
            ),
            (3306,),
            "startmysql", "stopmysql",
            "http://127.0.0.1/phpmyadmin/",
            os.path.join(root, "etc", "my.cnf"),
            (os.path.join(root, "var", "mysql", "*.err"),),
        ),
        Module(
            "proftpd", "ProFTPD",
            # ProFTPD rewrites its argv to "proftpd: (accepting connections)",
            # so the full path disappears from the command line.
            (os.path.join(root, "sbin", "proftpd"), "proftpd: ("),
            (21,),
            "startftp", "stopftp",
            None,
            os.path.join(root, "etc", "proftpd.conf"),
            (
                os.path.join(root, "logs", "proftpd.log"),
                os.path.join(root, "var", "proftpd", "start.err"),
            ),
        ),
    ]


MODULES = build_modules()


def module_log_paths(module):
    paths = []
    for pattern in module.logs:
        if any(char in pattern for char in "*?["):
            paths.extend(sorted(
                glob.glob(pattern), key=os.path.getmtime, reverse=True))
        else:
            paths.append(pattern)
    return paths
