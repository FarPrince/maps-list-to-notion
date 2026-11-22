import QtQuick
import M3E

// A filled text field in the M3E look (the module has none): a tonal container with large corners, a label above,
// an optional leading icon, a primary outline while focused, and a show/hide toggle for secrets.
Item {
    id: f
    property Scheme cs: Theme.scheme
    property string label: ""
    property string placeholder: ""
    property string icon: ""
    property bool secret: false
    property bool revealed: false
    property alias text: input.text
    property string supporting: ""
    signal accepted()
    implicitWidth: 320
    implicitHeight: col.implicitHeight

    Column {
        id: col
        width: parent.width
        spacing: 6
        Text {
            visible: f.label !== ""
            text: f.label
            color: input.activeFocus ? f.cs.primary : f.cs.fgSurfaceVariant
            font.pixelSize: Theme.labelLarge
            font.weight: Font.DemiBold
            leftPadding: 4
        }
        Rectangle {
            id: box
            width: parent.width
            height: 52
            radius: Theme.lg
            color: f.cs.surfaceContainerHighest
            border.width: input.activeFocus ? 2 : 0
            border.color: f.cs.primary
            Behavior on border.width { NumberAnimation { duration: Theme.fastEffects } }
            StateLayer { tint: f.cs.fgSurface; hovered: hover.hovered && !input.activeFocus }
            HoverHandler { id: hover; cursorShape: Qt.IBeamCursor }
            TapHandler { onTapped: input.forceActiveFocus() }
            Row {
                anchors.fill: parent
                anchors.leftMargin: 16
                anchors.rightMargin: f.secret ? 4 : 16
                spacing: 12
                Icon {
                    visible: f.icon !== ""
                    icon: f.icon
                    size: 20
                    color: input.activeFocus ? f.cs.primary : f.cs.fgSurfaceVariant
                    anchors.verticalCenter: parent.verticalCenter
                }
                Item {
                    width: parent.width - (f.icon !== "" ? 32 : 0) - (f.secret ? 48 : 0)
                    height: parent.height
                    TextInput {
                        id: input
                        anchors.left: parent.left
                        anchors.right: parent.right
                        anchors.verticalCenter: parent.verticalCenter
                        color: f.cs.fgSurface
                        selectionColor: f.cs.primary
                        selectedTextColor: f.cs.fgPrimary
                        font.pixelSize: Theme.body + 1
                        clip: true
                        selectByMouse: true
                        echoMode: f.secret && !f.revealed ? TextInput.Password : TextInput.Normal
                        onAccepted: f.accepted()
                    }
                    Text {
                        anchors.verticalCenter: parent.verticalCenter
                        width: parent.width
                        elide: Text.ElideRight
                        visible: input.text === "" && !input.preeditText
                        text: f.placeholder
                        color: f.cs.fgSurfaceVariant
                        opacity: .75
                        font.pixelSize: Theme.body + 1
                    }
                }
                IconButton {
                    visible: f.secret
                    anchors.verticalCenter: parent.verticalCenter
                    icon: f.revealed ? "" : ""
                    iconSize: 20
                    tip: f.revealed ? "Hide" : "Show"
                    onClicked: f.revealed = !f.revealed
                }
            }
        }
        Text {
            visible: f.supporting !== ""
            width: parent.width
            text: f.supporting
            wrapMode: Text.Wrap
            color: f.cs.fgSurfaceVariant
            font.pixelSize: Theme.bodySmall
            leftPadding: 4
        }
    }
}
