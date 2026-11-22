import QtQuick
import QtQuick.Controls.Basic
import M3E

// Icon buttons are circles that become rounded squares when pressed or toggled on. [tonal] gives them a filled
// secondary-container background, as Material's filledTonal; [toggled] marks a mode that is on (shuffle, repeat).
Item {
    id: b
    property Scheme cs: Theme.scheme
    property string icon: ""
    property real iconSize: 24
    property bool tonal: false
    property bool toggled: false
    property bool enabled_: true
    property string tip: ""
    property real w: 40
    property real h: 40
    property color fg: toggled ? cs.fgSecondaryContainer : tonal ? cs.fgSecondaryContainer : cs.fgSurfaceVariant
    signal clicked(var mouse)
    implicitWidth: w
    implicitHeight: h
    opacity: enabled_ ? 1 : 0.38

    Rectangle {
        id: bg
        anchors.fill: parent
        radius: b.toggled ? 14 : area.pressed ? 12 : Math.min(width, height) / 2
        color: b.toggled || b.tonal ? b.cs.secondaryContainer : "transparent"
        Behavior on radius { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
        StateLayer { tint: b.fg; hovered: area.containsMouse && b.enabled_; pressed: area.pressed }
    }
    Icon {
        anchors.centerIn: parent
        icon: b.icon
        size: b.iconSize
        color: b.fg
    }
    MouseArea {
        id: area
        anchors.fill: parent
        hoverEnabled: true
        enabled: b.enabled_
        cursorShape: Qt.PointingHandCursor
        acceptedButtons: Qt.LeftButton
        onClicked: (m) => b.clicked(m)
    }
    ToolTip.visible: tip !== "" && area.containsMouse
    ToolTip.delay: 600
    ToolTip.text: tip
}
