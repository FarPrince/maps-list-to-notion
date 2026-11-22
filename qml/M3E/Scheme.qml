import QtQuick

// One Material color scheme: from JSON (tools/scheme-gen), or a blend of two schemes ([from] → [to] by [t]), for a
// surface that moves between two themes. With [animate], a new scheme fades in over 200 ms, as Flutter's AnimatedTheme.
QtObject {
    id: s
    property string json: ""
    property QtObject from: null
    property QtObject to: null
    property real t: 0
    property bool animate: false

    readonly property var raw: json === "" ? ({}) : JSON.parse(json)
    property var old: ({})
    property real k: 1
    property var _shown: ({})
    onRawChanged: {
        if (animate && Object.keys(_shown).length > 0) {
            // from the colors on screen, even halfway through a fade
            const now = {}
            for (const n in _shown) now[n] = k >= 1 || old[n] === undefined ? _shown[n] : mix(old[n], _shown[n], k)
            old = now; k = 0; fade.restart()
        }
        _shown = raw
    }
    function mix(a, b, k) { // a and b may be colors or the scheme's color strings
        const x = Qt.tint(a, "transparent"), y = Qt.tint(b, "transparent")
        return Qt.rgba(x.r + (y.r - x.r) * k, x.g + (y.g - x.g) * k, x.b + (y.b - x.b) * k, x.a + (y.a - x.a) * k)
    }
    property NumberAnimation fade: NumberAnimation { target: s; property: "k"; from: 0; to: 1; duration: 200 }

    // Roles named on… in Material are fg… here: a QML property called onPrimary would read as a signal handler.
    function pick(name) {
        if (from && to) {
            const prop = name.startsWith("on") ? "fg" + name.slice(2) : name
            const a = from[prop], b = to[prop]
            if (t <= 0) return a
            if (t >= 1) return b
            return mix(a, b, t)
        }
        const b = raw[name] !== undefined ? raw[name] : "#ff808080"
        return k >= 1 || old[name] === undefined ? b : mix(old[name], b, k)
    }

    readonly property color primary: pick("primary")
    readonly property color fgPrimary: pick("onPrimary")
    readonly property color primaryContainer: pick("primaryContainer")
    readonly property color fgPrimaryContainer: pick("onPrimaryContainer")
    readonly property color inversePrimary: pick("inversePrimary")
    readonly property color secondary: pick("secondary")
    readonly property color fgSecondary: pick("onSecondary")
    readonly property color secondaryContainer: pick("secondaryContainer")
    readonly property color fgSecondaryContainer: pick("onSecondaryContainer")
    readonly property color tertiary: pick("tertiary")
    readonly property color fgTertiary: pick("onTertiary")
    readonly property color tertiaryContainer: pick("tertiaryContainer")
    readonly property color fgTertiaryContainer: pick("onTertiaryContainer")
    readonly property color error: pick("error")
    readonly property color fgError: pick("onError")
    readonly property color errorContainer: pick("errorContainer")
    readonly property color fgErrorContainer: pick("onErrorContainer")
    readonly property color surface: pick("surface")
    readonly property color fgSurface: pick("onSurface")
    readonly property color fgSurfaceVariant: pick("onSurfaceVariant")
    readonly property color surfaceContainerLowest: pick("surfaceContainerLowest")
    readonly property color surfaceContainerLow: pick("surfaceContainerLow")
    readonly property color surfaceContainer: pick("surfaceContainer")
    readonly property color surfaceContainerHigh: pick("surfaceContainerHigh")
    readonly property color surfaceContainerHighest: pick("surfaceContainerHighest")
    readonly property color inverseSurface: pick("inverseSurface")
    readonly property color fgInverseSurface: pick("onInverseSurface")
    readonly property color outline: pick("outline")
    readonly property color outlineVariant: pick("outlineVariant")
}
