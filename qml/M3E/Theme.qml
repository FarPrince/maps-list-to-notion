pragma Singleton
import QtQuick

// Material 3 Expressive tokens: the color scheme, the shape scale, motion (the springs as durations and eases) and
// the type scale. Set [schemeJson] from tools/scheme-gen (or your own source) and the whole UI follows, with a fade.
QtObject {
    id: theme

    // ── color ──
    property string schemeJson: ""
    readonly property Scheme scheme: Scheme { json: theme.schemeJson; animate: true }

    // ── shapes (dp): Expressive's extended corner scale ──
    readonly property real xs: 4
    readonly property real sm: 8
    readonly property real md: 12
    readonly property real lg: 16
    readonly property real lgPlus: 20
    readonly property real xl: 28
    readonly property real xlPlus: 32
    readonly property real xxl: 48

    // ── motion ──
    // Expressive motion is springs. Qt animates by duration and easing, so each spring is its settle time, and the
    // spatial ones (that move or resize) an OutBack ease whose overshoot matches the spring's bounce. Effects (fades,
    // colors) never overshoot. See docs/04-motion.md for how these were derived.
    readonly property int fastSpatial: 333   // stiffness 800, damping .6
    readonly property int spatial: 383       // stiffness 380, damping .8
    readonly property int slowSpatial: 529   // stiffness 200, damping .8
    readonly property int fastEffects: 125   // stiffness 3800, damping 1
    readonly property int effects: 196       // stiffness 1600, damping 1
    readonly property int slowEffects: 275   // stiffness 800, damping 1
    readonly property real fastOvershoot: 1.6
    readonly property real overshoot: 0.6
    // Material's emphasized ease (Flutter's easeInOutCubicEmphasized): two cubics joined at (1/6, .4), for
    // easing.type: Easing.BezierSpline, and as a function of t for values you derive by hand
    readonly property var emphasized: [.05, 0, .133333, .06, .166666, .4, .208333, .82, .25, 1, 1, 1]
    function cubic(x1, y1, x2, y2, t) {
        const at = (a, b, s) => 3 * (1 - s) * (1 - s) * s * a + 3 * (1 - s) * s * s * b + s * s * s
        let lo = 0, hi = 1
        for (let i = 0; i < 24; i++) { const m = (lo + hi) / 2; if (at(x1, x2, m) < t) lo = m; else hi = m }
        return at(y1, y2, (lo + hi) / 2)
    }
    function emphasize(t) {
        const mx = .166666, my = .4
        if (t <= 0) return 0
        if (t >= 1) return 1
        if (t < mx) return my * cubic(.05 / mx, 0, .133333 / mx, .06 / my, t / mx)
        return my + (1 - my) * cubic((.208333 - mx) / (1 - mx), (.82 - my) / (1 - my), (.25 - mx) / (1 - mx), 1, (t - mx) / (1 - mx))
    }
    function inOutCubic(t) { return t < .5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2 }

    // ── type: Material 3 sizes; Expressive asks for heavier (emphasized) weights on titles and labels ──
    readonly property int displaySmall: 36
    readonly property int headlineSmall: 24
    readonly property int titleLarge: 22
    readonly property int titleMedium: 16
    readonly property int titleSmall: 14
    readonly property int body: 14
    readonly property int bodySmall: 12
    readonly property int labelLarge: 14
    readonly property int labelSmall: 11

    // ── icons: Google's Material Icons fonts (dnf install material-icons-fonts), the Round style by default as it
    // suits Expressive's rounded shapes; or a font file set in [iconSource] (Flutter's copy has other code points) ──
    property string iconFamily: "Material Icons Round"
    property url iconSource: ""
    readonly property FontLoader iconLoader: FontLoader { source: theme.iconSource }
    readonly property string iconFont: iconSource.toString() !== "" && iconLoader.status === FontLoader.Ready
                                       ? iconLoader.name : iconFamily

    // Colors from a scheme are color values; a plain string ("#80ff0000") has no .r/.g/.b, so build colors with Qt.rgba
    function alpha(c, a) { return Qt.rgba(c.r, c.g, c.b, a) }
    function mix(a, b, t) { return Qt.rgba(a.r + (b.r - a.r) * t, a.g + (b.g - a.g) * t, a.b + (b.b - a.b) * t, a.a + (b.a - a.a) * t) }
}
