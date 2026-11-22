import QtQuick

// Scrolling that matches the Plasma desktop. Put it in a Flickable (or ListView, GridView) and set [view]. A wheel notch moves 20 px x the system's "lines per wheel step" with a short glide, as
// Kirigami's WheelHandler does. On Wayland a mouse wheel carries pixel deltas too, so only a touchpad's are followed:
// nothing until they pass the touch slop, then a drag, and on release a fling at the speed a least-squares fit of the
// last 100 ms gives.
WheelHandler {
    id: handler

    property bool horizontal: false
    property bool reducedMotion: false // Jumps instead of gliding, and never flings.
    required property Flickable view // A Flickable reparents its children, so parent won't do.
    readonly property real step: 20 * Math.max(1, Qt.styleHints.wheelScrollLines)
    readonly property real padScale: 5.3
    readonly property real slop: 18
    readonly property string axis: horizontal ? "contentX" : "contentY"
    readonly property bool active: glide.running || fling.running || dragging
    property real goal: 0
    property bool dragging: false // The touchpad's moves have passed the slop.
    property real moved: 0 // The gesture's distance so far.
    property var samples: [] // The gesture's last 20 moves, as [time, moved].

    target: null
    acceptedDevices: PointerDevice.Mouse | PointerDevice.TouchPad

    function clamped(position) {
        const low = horizontal ? view.originX - view.leftMargin : view.originY - view.topMargin;
        const high = horizontal ? view.originX + view.contentWidth + view.rightMargin - view.width : view.originY + view.contentHeight + view.bottomMargin - view.height;
        return Math.max(low, Math.min(Math.max(low, high), position));
    }

    function overflows() {
        return horizontal ? view.contentWidth + view.leftMargin + view.rightMargin > view.width : view.contentHeight + view.topMargin + view.bottomMargin > view.height;
    }

    onWheel: event => {
        if (!overflows()) {
            event.accepted = false;
            return;
        }
        const pad = (event.device && event.device.type === PointerDevice.TouchPad) || event.phase !== Qt.NoScrollPhase;
        if (pad && event.phase === Qt.ScrollEnd) {
            release();
            return;
        }
        view.cancelFlick();
        fling.stop();
        const pixels = horizontal && event.pixelDelta.x !== 0 ? event.pixelDelta.x : event.pixelDelta.y;
        if (pad && pixels !== 0) {
            glide.stop();
            const delta = -padScale * pixels;
            moved += delta;
            samples = samples.concat([[Date.now(), moved]]).slice(-20);
            if (!dragging && Math.abs(moved) > slop) {
                dragging = true; // The slop itself is never scrolled.
            } else if (dragging) {
                view[axis] = clamped(view[axis] + delta);
            }
            return;
        }
        const angle = horizontal && event.angleDelta.x !== 0 ? event.angleDelta.x : event.angleDelta.y;
        if (angle === 0) {
            event.accepted = false;
            return;
        }
        goal = clamped((glide.running ? goal : view[axis]) - angle / 120 * step);
        glide.to = goal;
        glide.restart();
    }

    // The fingers left the touchpad: a fling if they were still moving fast enough.
    function release() {
        const now = Date.now();
        const fit = dragging && samples.length > 0 && now - samples[samples.length - 1][0] <= 40 ? velocity(samples) : null;
        dragging = false;
        moved = 0;
        samples = [];
        if (fit && !reducedMotion && Math.abs(fit.speed) > 50 && Math.abs(fit.offset) > slop) {
            fling.go(Math.max(-8000, Math.min(8000, fit.speed)));
        }
    }

    // The speed in px/s at the newest sample, from a quadratic fit of the samples within 100 ms of it that follow each
    // other by at most 40 ms. Null without three of them at different times.
    function velocity(list) {
        const newest = list[list.length - 1];
        const times = [], positions = [];
        let previous = newest;
        for (let i = list.length - 1; i >= 0; i--) {
            if (newest[0] - list[i][0] > 100 || previous[0] - list[i][0] > 40) {
                break;
            }
            times.push(list[i][0] - newest[0]);
            positions.push(list[i][1]);
            previous = list[i];
        }
        if (new Set(times).size < 3) {
            return null;
        }
        // The normal equations of y = a + b t + c t^2, solved for b by Cramer's rule.
        const n = times.length;
        let t1 = 0, t2 = 0, t3 = 0, t4 = 0, y0 = 0, y1 = 0, y2 = 0;
        for (let i = 0; i < n; i++) {
            const t = times[i], y = positions[i];
            t1 += t;
            t2 += t * t;
            t3 += t * t * t;
            t4 += t * t * t * t;
            y0 += y;
            y1 += t * y;
            y2 += t * t * y;
        }
        const det3 = (a, b, c, d, e, f, g, h, k) => a * (e * k - f * h) - b * (d * k - f * g) + c * (d * h - e * g);
        const det = det3(n, t1, t2, t1, t2, t3, t2, t3, t4);
        if (Math.abs(det) < 1e-9) {
            return null;
        }
        return {
            speed: det3(n, y0, t2, t1, y1, t3, t2, y2, t4) / det * 1000,
            offset: newest[1] - previous[1]
        };
    }

    property NumberAnimation glide: NumberAnimation {
        target: handler.view
        property: handler.axis
        duration: handler.reducedMotion ? 0 : 200
        easing.type: Easing.OutCubic
    }

    // Android's spline fling. It stops at either end.
    property FrameAnimation fling: FrameAnimation {
        readonly property real decel: Math.log(0.78) / Math.log(0.9)
        property real from: 0
        property real distance: 0
        property real length: 1

        function go(speed) {
            const reference = 0.015 * 9.80665 * 39.37 * 160 * 0.84 / 0.35;
            length = decel * 0.35 * Math.pow(Math.abs(speed) / reference, 1 / (decel - 1));
            distance = speed * length / decel;
            from = handler.view[handler.axis];
            restart();
        }

        onTriggered: {
            const t = Math.min(1, elapsedTime / length);
            const position = from + distance * (1 - Math.pow(1 - t, decel));
            handler.view[handler.axis] = handler.clamped(position);
            if (t >= 1 || handler.view[handler.axis] !== position) {
                stop();
            }
        }
    }

    property Connections drag: Connections {
        target: handler.view
        function onDraggingChanged() {
            if (handler.view.dragging) {
                handler.fling.stop();
            }
        }
    }
}
