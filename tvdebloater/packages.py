"""Curated Android TV / TCL package safety data: categories, protect list, descriptions.

Edit this file to extend the curated list — entries added here are
automatically classified and described in the UI.
"""

# Hard-blocked: disabling any of these can brick the UI or break recovery.
PROTECTED = frozenset({
    "android",
    "com.android.settings",
    "com.android.systemui",
    "com.android.tv",
    "com.android.providers.tv",
    "com.android.shell",
    "com.android.packageinstaller",
    "com.android.bluetooth",
    "com.android.documentsui",
    "com.android.externalstorage",
    "com.google.android.gms",           # Play Services — everything depends on this
    "com.google.android.gsf",
    "com.google.android.packageinstaller",
    "com.google.android.backup",
    "com.tcl.tv",                       # core TV elements (HDMI/AV switching)
    "com.tcl.engineeringmode",
    "com.tcl.systemui",
})

# Curated: package -> (category, short description). Category in recommended|risky.
# Values gathered from real TCL/Google TV debloat lists (see README.md sources).
CURATED = {
    # ---- Google / Google TV ----
    "com.google.android.videos": ("recommended", "Google TV movie & show storefront"),
    "com.android.vending": ("risky", "Play Store — disabling stops app updates & installs"),
    "com.google.android.youtube": ("recommended", "YouTube app (keep if you use it)"),
    "com.google.android.apps.youtube.kids": ("recommended", "YouTube Kids"),
    "com.google.android.apps.youtube.music": ("recommended", "YouTube Music"),
    "com.google.android.play.games": ("recommended", "Google Play Games"),
    "com.google.android.tvrecommendations": ("recommended", "Content recommendation rows on home screen"),
    "com.google.android.leanbacklauncher.recommendations": ("recommended", "Google 'Shop' row on home screen"),
    "com.google.android.feedback": ("recommended", "Feedback agent (phone home)"),
    "com.google.android.apps.tv.dreamx": ("recommended", "Ambient screensaver / photo frame"),
    "com.google.android.apps.wellbeing": ("recommended", "Digital Wellbeing dashboard"),
    "com.google.android.apps.tachyon": ("recommended", "Google Meet / Duo"),
    "com.google.android.gms.cast.receiver": ("risky", "Chromecast receiver — BREAKS screen casting"),
    "com.google.android.apps.mediashell": ("risky", "Cast media receiver — BREAKS casting"),
    "com.google.android.apps.tv.launcherx": ("risky", "Google TV home launcher — disables home screen! Install FLauncher first"),
    "com.google.android.tvlauncher": ("risky", "Legacy Android TV launcher — same caveat"),
    "com.google.android.apps.tv.home": ("risky", "TV home activity (launcher-related)"),
    "com.google.android.googlequicksearchbox": ("risky", "Google search / assistant"),
    "com.google.android.apps.googleassistant": ("risky", "Google Assistant"),
    "com.google.android.apps.setupwizard": ("risky", "Setup wizard (blocks factory-reset flow if disabled)"),
    "com.google.android.apps.tv.search": ("risky", "TV search (used by assistant)"),
    "com.google.android.tv": ("risky", "Google TV app / content feed"),
    "com.google.android.apps.mediaconnect": ("risky", "Phone-to-TV media connect"),
    "com.google.android.apps.remotecontroller": ("risky", "Phone remote control app"),
    # ---- TCL ----
    "com.tcl.gallery": ("recommended", "TCL Gallery app"),
    "com.tcl.notereminder": ("recommended", "Notes & reminders"),
    "com.tcl.partnercustomizer": ("recommended", "Partner content customizer"),
    "com.tcl.appmarket2": ("recommended", "TCL app store"),
    "com.tcl.messagebox": ("recommended", "TCL message box"),
    "com.tcl.dashboard": ("recommended", "TCL dashboard"),
    "com.tcl.exhibit": ("recommended", "TCL exhibit / display promo"),
    "com.tcl.magiconnectfree": ("recommended", "Magic Connect (phone mirroring)"),
    "com.tcl.ocean.instructions": ("recommended", "Built-in TV instruction manuals"),
    "com.tcl.tvweishi": ("recommended", "TCL video / Weishi"),
    "com.tcl.appstatecontroller": ("recommended", "App lifecycle helper"),
    "com.tcl.MultiScreenInteraction_TV": ("recommended", "Multi-screen interaction"),
    "com.tcl.ui_mediaCenter": ("recommended", "USB media browser"),
    "com.tcl.smartalexa": ("recommended", "Alexa voice integration (keep if you use Alexa)"),
    "com.tcl.livetv": ("recommended", "Live TV tuner app (keep for antenna/cable)"),
    "com.tcl.bi": ("recommended", "TCL telemetry (China builds)"),
    "com.tcl.tshop": ("recommended", "TCL shop (China builds)"),
    "android.autoinstalls.config.tcl.device": ("recommended", "OEM one-shot auto-install manifest"),
    "com.tcl.guard": ("risky", "TCL guard (function unclear — at own risk)"),
    "com.tcl.smarttv": ("risky", "TCL Smart TV extras"),
    "com.tcl.browser": ("risky", "TCL web browser"),
    "com.ktcp.video": ("risky", "VOD client — core video on some China models"),
    "com.netflix.ninja": ("risky", "Netflix (preinstalled) — keep if you use it"),
}

CATEGORY_ORDER = {"recommended": 0, "risky": 1, "unknown": 2, "protected": 3}
CATEGORY_LABEL = {"recommended": "Recommended", "risky": "Risky", "unknown": "Unknown", "protected": "Protected"}


def category_of(pkg: str) -> str:
    if pkg in PROTECTED:
        return "protected"
    if pkg in CURATED:
        return CURATED[pkg][0]
    return "unknown"


def describe(pkg: str) -> str:
    if pkg in CURATED:
        return CURATED[pkg][1]
    if pkg in PROTECTED:
        return "Protected — core system package"
    return "Unrecognized package"
