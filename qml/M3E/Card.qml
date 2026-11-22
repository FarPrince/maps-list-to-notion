import QtQuick
import QtQuick.Effects
import M3E

// A card: a surface-container tile with large corners that lifts (springs up a little) under the pointer and
// squashes when pressed. [elevated] adds Material's soft two-layer shadow.
Item {
    id: c
    property Scheme cs: Theme.scheme
    property bool elevated: false
    property color color: cs.surfaceContainerHigh
    property real radius: Theme.xl
    default property alias content: body.data
    signal clicked()
    implicitWidth: 200
    implicitHeight: 120
    scale: area.pressed ? .97 : area.containsMouse ? 1.02 : 1
    Behavior on scale { NumberAnimation { duration: Theme.fastSpatial; easing.type: Easing.OutBack; easing.overshoot: Theme.fastOvershoot } }

    // Material's elevation is a wide soft shadow below and a tight one close to the edge
    RectangularShadow { visible: c.elevated; anchors.fill: bg; radius: c.radius; offset.y: 6; blur: 22; color: Qt.rgba(0, 0, 0, .28) }
    RectangularShadow { visible: c.elevated; anchors.fill: bg; radius: c.radius; offset.y: 2; blur: 6; color: Qt.rgba(0, 0, 0, .16) }
    Rectangle {
        id: bg
        anchors.fill: parent
        radius: c.radius
        color: c.color
        StateLayer { tint: c.cs.fgSurface; hovered: area.containsMouse; pressed: area.pressed }
    }
    Item { id: body; anchors.fill: parent }
    MouseArea { id: area; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: c.clicked() }
}
