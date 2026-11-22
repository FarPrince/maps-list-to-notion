import QtQuick
import M3E

// The Material state layer: a tint of the content color over the item while hovered (8%) or pressed (12%).
// Put it inside the item; it fills it with the item's own corners.
Rectangle {
    property color tint: "black"
    property bool hovered: false
    property bool pressed: false
    anchors.fill: parent
    radius: parent.radius !== undefined ? parent.radius : 0
    color: tint
    opacity: pressed ? 0.12 : hovered ? 0.08 : 0
    Behavior on opacity { NumberAnimation { duration: Theme.fastEffects } }
}
