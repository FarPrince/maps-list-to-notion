import QtQuick
import M3E

// Fades [target] out and in when [key] changes: the old content fades (130 ms) and sinks a little, [swap] asks for the
// new one, which fades in and rises (260 ms). With [instant] the content is swapped at once. [shown] is the key whose
// content is on screen; while it equals [key] the content can follow its data as it comes.
Item {
    id: f
    property Item target
    property string key: ""
    property bool instant: false
    property string shown: ""
    property real lift: 0
    readonly property bool settled: shown === key && !out.running
    signal swap()
    visible: false

    onKeyChanged: {
        if (key === shown || out.running) return
        if (instant || shown === "") {
            inn.stop()
            if (target) target.opacity = 1
            lift = 0
            shown = key
            swap()
            return
        }
        inn.stop()
        out.start()
    }
    ParallelAnimation {
        id: out
        NumberAnimation { target: f.target; property: "opacity"; to: 0; duration: 130; easing.type: Easing.InCubic }
        NumberAnimation { target: f; property: "lift"; to: 14; duration: 130; easing.type: Easing.InCubic }
        onFinished: {
            f.shown = f.key
            f.swap()
            inn.start()
        }
    }
    ParallelAnimation {
        id: inn
        NumberAnimation { target: f.target; property: "opacity"; from: 0; to: 1; duration: 260; easing.type: Easing.OutCubic }
        NumberAnimation { target: f; property: "lift"; from: 14; to: 0; duration: 260; easing.type: Easing.OutCubic }
    }
}
