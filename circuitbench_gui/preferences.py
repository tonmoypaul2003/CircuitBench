"""Preferences shared by desktop settings and their consumers."""

from pathlib import Path

from PyQt6.QtCore import QSettings, QStandardPaths


def preferences():
    return QSettings("CircuitBench", "CircuitBench")


def pref(key, default, settings=None):
    return (settings if settings is not None else preferences()).value(
        f"preferences/{key}", default, type=type(default))


def folder(key, settings=None):
    return pref(key, "", settings)


def recovery_dir():
    return Path(QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppLocalDataLocation)) / "Recovery"


def apply_new_project_defaults(project, settings):
    for key in ("temperature", "reltol", "abstol"):
        value = pref(key, "", settings)
        if value:
            project.simulation_options[key] = value
    profile = project.profiles.get("Transient")
    if profile is not None:
        profile.step = pref("transient_step", profile.step, settings)
        profile.stop = pref("transient_stop", profile.stop, settings)
