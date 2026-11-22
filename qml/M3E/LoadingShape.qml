import QtQuick
import QtQuick.Shapes
import M3E

// Expressive loading indicator: a solid shape that rotates and morphs through a few polygons and flowers.
Item {
    id: l
    property Scheme cs: Theme.scheme
    property real size: 40
    width: size
    height: size
    property real t: 0
    NumberAnimation on t { from: 0; to: 1; duration: 4200; loops: Animation.Infinite; running: l.visible }
    readonly property var shapes: [[0, 0], [5, .16], [4, .2], [7, .1], [3, .22], [6, .13]]
    function r(i, th) {
        const s = shapes[i % shapes.length]
        return s[0] === 0 ? 1 : 1 - s[1] + s[1] * Math.cos(s[0] * th)
    }
    Shape {
        anchors.fill: parent
        rotation: l.t * 360 * 1.5
        layer.enabled: true
        layer.samples: 4
        ShapePath {
            fillColor: l.cs.primary
            strokeColor: "transparent"
            PathPolyline {
                path: {
                    const x = l.t * l.shapes.length, i = Math.floor(x)
                    const u = Math.max(0, Math.min(1, (x - i - .35) / .65))
                    const e = 1 - Math.pow(1 - u, 3)
                    const R = l.size / 2 * .92, c = l.size / 2, pts = []
                    for (let k = 0; k <= 72; k++) {
                        const th = k / 72 * 2 * Math.PI
                        const rr = R * (l.r(i, th) + (l.r(i + 1, th) - l.r(i, th)) * e)
                        pts.push(Qt.point(c + rr * Math.cos(th), c + rr * Math.sin(th)))
                    }
                    return pts
                }
            }
        }
    }
}
