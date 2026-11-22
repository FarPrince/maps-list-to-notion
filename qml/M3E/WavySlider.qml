import QtQuick
import QtQuick.Shapes
import M3E

// Expressive progress slider: the played part is a travelling wave while [playing] and flattens when it stops; the handle is a rounded bar with a gap on both sides.
//
// The wave is drawn once, a little wider than the bar, into a layer; travelling only moves that layer behind a clip,
// so a step of the wave changes a transform and nothing is drawn again.
Item {
    id: s
    property Scheme cs: Theme.scheme
    property real value: 0
    property real max: 1
    property bool playing: false
    /// How far [value] moves per second while playing: the bar moves on in between reports on the clock's steps.
    property real advance: 0
    property bool enabled_: true
    signal moved(real v)
    signal released(real v)
    implicitHeight: 32

    readonly property real stroke: 4
    readonly property real waveLen: 34
    readonly property real amplitude: 3
    readonly property real gap: 6

    property bool dragging: area.pressed && area.dragged
    property real dragValue: 0
    readonly property bool waving: playing && !dragging && enabled_
    readonly property bool travelling: waving && Window.window && Window.window.visible

    // A 24 fps clock moves the wave and, between position reports, the bar (by the time since the report, at most 2 s).
    // It runs only while the wave travels and the app is in front, so a paused bar never asks for a frame.
    property real elapsed: 0
    property real valueAt: 0
    property real since: 0
    property real phase: 0
    onValueChanged: { valueAt = elapsed; since = 0 }
    Timer {
        interval: 42
        repeat: true
        running: s.travelling && Qt.application.state === Qt.ApplicationActive
        property real last: 0
        onRunningChanged: last = Date.now()
        onTriggered: {
            const now = Date.now()
            s.elapsed += Math.min(now - last, 200)
            last = now
            s.phase = s.elapsed / 1000 * 26
            s.since = Math.min(Math.max(0, s.elapsed - s.valueAt), 2000) / 1000
        }
    }
    readonly property real fraction: {
        if (max <= 0) return 0
        const v = dragging ? dragValue : value + (travelling ? advance * since : 0)
        return Math.max(0, Math.min(1, v / max))
    }

    property real amp: waving ? 1 : 0
    Behavior on amp { NumberAnimation { duration: 270; easing.type: Easing.OutCubic } }
    property real press: dragging ? 1 : 0
    Behavior on press { NumberAnimation { duration: 270; easing.type: Easing.OutCubic } }

    readonly property real hw: 4 + (2.5 - 4) * press
    readonly property real hx: fraction * (width - hw) + hw / 2
    readonly property color active: enabled_ ? cs.primary : Theme.alpha(cs.fgSurface, 0.38)
    readonly property color inactive: Theme.alpha(cs.fgSurface, 0.24)

    // played part
    Item {
        id: played
        x: 0
        width: Math.max(0, s.hx - s.hw / 2 - s.gap)
        height: parent.height
        clip: true
        Rectangle { // flat line, shown while the wave fades out
            x: 0
            width: parent.width
            y: (parent.height - s.stroke) / 2
            height: s.stroke
            radius: s.stroke / 2
            color: s.active
            opacity: 1 - s.amp
            visible: opacity > 0.01
        }
        Item {
            id: wave
            visible: s.amp > 0.01
            opacity: s.amp
            height: parent.height
            width: s.width + 2 * s.waveLen
            x: (s.phase % s.waveLen) - s.waveLen
            layer.enabled: true
            layer.samples: 4
            Shape {
                anchors.fill: parent
                ShapePath {
                    strokeColor: s.active
                    strokeWidth: s.stroke
                    fillColor: "transparent"
                    capStyle: ShapePath.RoundCap
                    joinStyle: ShapePath.RoundJoin
                    startX: 0
                    startY: wave.height / 2
                    PathPolyline {
                        path: {
                            const pts = []
                            const k = 2 * Math.PI / s.waveLen, cy = wave.height / 2
                            for (let x = 0; x <= wave.width; x += 2)
                                pts.push(Qt.point(x, cy + s.amplitude * Math.sin(k * x)))
                            return pts
                        }
                    }
                }
            }
        }
    }
    // the rest: a straight, quiet line
    Rectangle {
        x: s.hx + s.hw / 2 + s.gap
        width: Math.max(0, s.width - x)
        y: (parent.height - s.stroke) / 2
        height: s.stroke
        radius: s.stroke / 2
        color: s.inactive
        visible: width > s.stroke
    }
    // handle
    Rectangle {
        x: s.hx - s.hw / 2
        width: s.hw
        height: 20
        y: (parent.height - height) / 2
        radius: s.hw / 2
        color: s.active
    }
    MouseArea {
        id: area
        anchors.fill: parent
        enabled: s.enabled_ && s.max > 0
        cursorShape: enabled ? Qt.PointingHandCursor : Qt.ArrowCursor
        property bool dragged: false
        preventStealing: true
        function at(x) { return Math.max(0, Math.min(1, x / s.width)) * s.max }
        onPressed: (m) => { dragged = false; s.dragValue = at(m.x) }
        onPositionChanged: (m) => { if (pressed) { dragged = true; s.dragValue = at(m.x); s.moved(s.dragValue) } }
        onReleased: (m) => { s.dragValue = at(m.x); s.released(s.dragValue); dragged = false }
    }
}
