pragma ComponentBehavior: Bound
import QtQuick
import QtQuick.Controls.Basic
import M3E

Window {
    id: win
    required property QtObject backend
    width: 1040
    height: 720
    minimumWidth: 520
    minimumHeight: 420
    visible: true
    title: "Maps to Notion"
    color: cs.surface

    readonly property Scheme cs: Theme.scheme
    property string page: "lists"
    readonly property bool busy: backend.busy !== ""

    // Always dark, colored from the KDE accent (theme.py); follows accent changes live.
    Binding { target: Theme; property: "schemeJson"; value: win.backend.scheme }
    Component.onCompleted: Theme.iconFamily = "Material Icons Round"

    // icon code points (Material Icons Round, bundled in fonts/)
    readonly property var ic: ({
        add: "", map: "", place: "", link: "", key: "", storage: "",
        sync: "", preview: "", stop: "", del: "", check: "", error: "",
        download: "", dark: "", light: "", palette: "", bookmarks: "",
        info: "", travel: "", schedule: "", table: "", warning: ""
    })

    Rectangle { anchors.fill: parent; color: win.cs.surface }   // grabWindow doesn't include the window color

    component Heading: Column {
        property string title
        property string subtitle
        spacing: 6
        width: parent ? parent.width : 400
        Text { text: parent.title; color: win.cs.fgSurface; font.pixelSize: 32; font.weight: Font.Bold }
        Text {
            visible: text !== ""
            text: parent.subtitle; width: parent.width; wrapMode: Text.Wrap
            color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.body + 1; lineHeight: 1.15
        }
    }
    component Panel: Rectangle {
        default property alias content: inner.data
        property real pad: 20
        width: parent ? parent.width : 400
        height: inner.childrenRect.height + 2 * pad
        radius: Theme.xl
        color: win.cs.surfaceContainerLow
        Item { id: inner; x: parent.pad; y: parent.pad; width: parent.width - 2 * parent.pad; height: childrenRect.height }
    }
    component Body: Text {
        color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.body; wrapMode: Text.Wrap; lineHeight: 1.2
        textFormat: Text.StyledText; linkColor: win.cs.primary
        onLinkActivated: (l) => Qt.openUrlExternally(l)
        HoverHandler { cursorShape: parent.hoveredLink ? Qt.PointingHandCursor : Qt.ArrowCursor }
    }
    component Badge: Rectangle {
        property string icon
        property color tint: win.cs.secondaryContainer
        property color fg: win.cs.fgSecondaryContainer
        width: 48; height: 48; radius: Theme.lg; color: tint
        Icon { anchors.centerIn: parent; icon: parent.icon; size: 24; color: parent.fg }
    }

    // ── navigation rail ──
    Rectangle {
        id: rail
        width: 96
        height: parent.height
        color: win.cs.surfaceContainer
        Column {
            y: 28
            width: parent.width
            spacing: 14
            Rectangle {
                anchors.horizontalCenter: parent.horizontalCenter
                width: 56; height: 56; radius: Theme.lg
                color: win.cs.primaryContainer
                Icon { anchors.centerIn: parent; icon: win.ic.place; size: 28; color: win.cs.fgPrimaryContainer }
            }
            Item { width: 1; height: 18 }
            Repeater {
                model: [{ key: "lists", label: "Lists", icon: win.ic.bookmarks },
                        { key: "notion", label: "Notion", icon: win.ic.table },
                        { key: "sync", label: "Sync", icon: win.ic.sync }]
                delegate: Item {
                    id: dest
                    required property var modelData
                    readonly property bool on: win.page === modelData.key
                    width: rail.width; height: 64
                    Rectangle {
                        id: pill
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 4
                        width: dest.on ? 56 : 32; height: 32; radius: 16
                        color: dest.on ? win.cs.secondaryContainer : "transparent"
                        Behavior on width { NumberAnimation { duration: Theme.fastSpatial; easing.type: Easing.OutBack; easing.overshoot: Theme.fastOvershoot } }
                        StateLayer { tint: win.cs.fgSurface; hovered: ma.containsMouse; pressed: ma.pressed }
                        Icon {
                            anchors.centerIn: parent; icon: dest.modelData.icon; size: 22
                            color: dest.on ? win.cs.fgSecondaryContainer : win.cs.fgSurfaceVariant
                        }
                    }
                    Text {
                        anchors.horizontalCenter: parent.horizontalCenter
                        y: 42
                        text: dest.modelData.label
                        color: dest.on ? win.cs.fgSurface : win.cs.fgSurfaceVariant
                        font.pixelSize: 12; font.weight: dest.on ? Font.Bold : Font.Medium
                    }
                    MouseArea { id: ma; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.PointingHandCursor; onClicked: win.page = dest.modelData.key }
                }
            }
        }
    }

    // ── pages ──
    Item {
        id: stage
        anchors.left: rail.right
        anchors.right: parent.right
        anchors.top: parent.top
        anchors.bottom: parent.bottom
        FadeThrough { id: fade; target: content; key: win.page; onSwap: loader.sourceComponent = win.pageComponent(win.page) }
        Item {
            id: content
            anchors.fill: parent
            transform: Translate { y: fade.lift }
            Flickable {
                id: flick
                anchors.fill: parent
                contentHeight: loader.height + 2 * loader.y
                boundsBehavior: Flickable.StopAtBounds
                clip: true
                ScrollBar.vertical: ScrollBar {}
                WheelScroll { view: flick }
                Loader {
                    id: loader
                    // fills the window, with narrower margins on small windows
                    readonly property real margin: flick.width < 720 ? 24 : 48
                    x: margin; y: flick.width < 720 ? 28 : 44
                    width: flick.width - 2 * margin
                    sourceComponent: win.pageComponent(win.page)
                }
            }
        }
    }
    function pageComponent(p) { return p === "lists" ? listsPage : p === "notion" ? notionPage : syncPage }

    // ── Lists ──
    Component {
        id: listsPage
        Column {
            spacing: 24
            Heading {
                title: "Your lists"
                subtitle: "Paste the share link of a Google Maps list (Saved → list → Share). Each list's name becomes a tag in Notion, so a place saved in several lists gets several tags."
            }
            Row {
                width: parent.width
                spacing: 12
                MTextField {
                    id: linkField
                    width: parent.width - addBtn.width - 12
                    icon: win.ic.link
                    placeholder: "https://maps.app.goo.gl/…"
                    onAccepted: addBtn.clicked()
                }
                PillButton {
                    id: addBtn
                    h: 52
                    icon: win.ic.add; text: "Add list"
                    enabled_: !win.busy && linkField.text.trim() !== ""
                    onClicked: { win.backend.addList(linkField.text); linkField.text = "" }
                }
            }
            Row {
                visible: win.backend.busy === "add"
                spacing: 12
                LoadingShape { size: 28 }
                Text { text: win.backend.status; color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.body; anchors.verticalCenter: parent.verticalCenter }
            }
            Text {
                visible: win.backend.busy === "" && win.backend.status.startsWith("⚠")
                width: parent.width; wrapMode: Text.Wrap
                text: win.backend.status; color: win.cs.error; font.pixelSize: Theme.body
            }
            Panel {
                visible: win.backend.lists.length === 0
                Column {
                    width: parent.width
                    spacing: 10
                    Badge { icon: win.ic.place }
                    Text { text: "No lists yet"; color: win.cs.fgSurface; font.pixelSize: Theme.titleMedium; font.weight: Font.Bold }
                    Body { width: parent.width; text: "Add a list above. The list has to be shared (anyone with the link can view)." }
                }
            }
            Column {
                width: parent.width
                spacing: 8
                Repeater {
                    model: win.backend.lists
                    delegate: Rectangle {
                        id: row
                        required property var modelData
                        required property int index
                        width: parent.width
                        height: 84
                        radius: index === 0 && win.backend.lists.length === 1 ? Theme.xl
                              : 6
                        topLeftRadius: index === 0 ? Theme.xl : 6
                        topRightRadius: index === 0 ? Theme.xl : 6
                        bottomLeftRadius: index === win.backend.lists.length - 1 ? Theme.xl : 6
                        bottomRightRadius: index === win.backend.lists.length - 1 ? Theme.xl : 6
                        color: win.cs.surfaceContainerLow
                        Badge { x: 18; anchors.verticalCenter: parent.verticalCenter; icon: win.ic.map; tint: win.cs.primaryContainer; fg: win.cs.fgPrimaryContainer }
                        Column {
                            x: 82
                            width: parent.width - 82 - 64
                            anchors.verticalCenter: parent.verticalCenter
                            spacing: 3
                            Text { text: row.modelData.title; color: win.cs.fgSurface; font.pixelSize: Theme.titleMedium; font.weight: Font.Bold; elide: Text.ElideRight; width: parent.width }
                            Text {
                                width: parent.width; elide: Text.ElideRight
                                text: row.modelData.count + " places" + (row.modelData.lastSynced ? " · synced " + row.modelData.lastSynced : " · not synced yet")
                                color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.body
                            }
                            Text { text: row.modelData.url; color: win.cs.fgSurfaceVariant; opacity: .7; font.pixelSize: Theme.bodySmall; elide: Text.ElideMiddle; width: parent.width }
                        }
                        IconButton {
                            anchors.right: parent.right; anchors.rightMargin: 16
                            anchors.verticalCenter: parent.verticalCenter
                            icon: win.ic.del; tip: "Remove from backup (Notion rows stay until the next sync)"
                            enabled_: !win.busy
                            onClicked: win.backend.removeList(row.index)
                        }
                    }
                }
            }
        }
    }

    // ── Notion ──
    Component {
        id: notionPage
        Column {
            spacing: 24
            Heading {
                title: "Notion"
                subtitle: "The app only ever sees the one database you connect, and it only adds columns it needs. It never renames or removes yours."
            }
            Panel {
                Column {
                    width: parent.width
                    spacing: 14
                    Row {
                        spacing: 14
                        Badge { icon: win.ic.info }
                        Text { text: "Setup"; color: win.cs.fgSurface; font.pixelSize: Theme.titleMedium; font.weight: Font.Bold; anchors.verticalCenter: parent.verticalCenter }
                    }
                    Body {
                        width: parent.width
                        text: "1. Create an <b>internal integration</b> at <a href=\"https://www.notion.so/profile/integrations\">notion.so/profile/integrations</a> with read, update and insert content, and copy its secret.<br>"
                            + "2. Create an empty database (a full-page database is easiest). In its <b>⋯</b> menu choose <b>Connections</b> and add the integration. Share nothing else with it.<br>"
                            + "3. Paste the secret and the database link below.<br><br>"
                            + "The sync adds the columns <b>Note</b>, <b>Description</b>, <b>Category</b>, <b>Address</b>, <b>Link</b> and <b>Tags</b>; the database's title column holds the place name."
                    }
                }
            }
            MTextField {
                id: tokenField
                width: parent.width
                label: "Integration secret"
                icon: win.ic.key
                secret: true
                placeholder: win.backend.hasToken ? "Saved in your keyring (paste to replace)" : "ntn_…"
            }
            MTextField {
                id: dbField
                width: parent.width
                label: "Database link"
                icon: win.ic.storage
                placeholder: "https://www.notion.so/…"
                text: win.backend.database
            }
            Row {
                spacing: 12
                PillButton {
                    icon: win.ic.check; text: "Save and test"
                    enabled_: !win.busy && (tokenField.text !== "" || win.backend.hasToken) && dbField.text.trim() !== ""
                    onClicked: { win.backend.saveNotion(tokenField.text, dbField.text); tokenField.text = "" }
                }
                LoadingShape { visible: win.backend.busy === "test"; size: 32; anchors.verticalCenter: parent.verticalCenter }
            }
            Rectangle {
                visible: win.backend.connection !== ""
                width: parent.width
                height: connText.implicitHeight + 32
                radius: Theme.lg
                color: win.backend.connectionOk ? win.cs.secondaryContainer : win.cs.errorContainer
                Icon {
                    x: 16; y: 16; size: 22
                    icon: win.backend.connectionOk ? win.ic.check : win.ic.error
                    color: win.backend.connectionOk ? win.cs.fgSecondaryContainer : win.cs.fgErrorContainer
                }
                Text {
                    id: connText
                    x: 50; y: 16; width: parent.width - 66
                    text: win.backend.connection.replace(/^⚠ /, "")
                    wrapMode: Text.Wrap
                    color: win.backend.connectionOk ? win.cs.fgSecondaryContainer : win.cs.fgErrorContainer
                    font.pixelSize: Theme.body
                }
            }
        }
    }

    // ── Sync ──
    Component {
        id: syncPage
        Column {
            spacing: 24
            Heading {
                title: "Sync"
                subtitle: "Mirrors your lists into Notion: new places are added, changed ones updated, and places removed from every synced list are moved to Notion's trash (restorable for 30 days). Rows you made by hand are never touched."
            }
            Panel {
                Column {
                    width: parent.width
                    spacing: 14
                    Item {
                        width: parent.width
                        height: Math.max(48, descCol.implicitHeight)
                        Badge { id: descBadge; icon: win.ic.travel }
                        Column {
                            id: descCol
                            x: 62
                            width: parent.width - 62 - 70
                            spacing: 4
                            Text { text: "Google descriptions"; color: win.cs.fgSurface; font.pixelSize: Theme.titleMedium; font.weight: Font.Bold }
                            Body {
                                width: parent.width
                                text: "Reads each place's page for Google's summary and category (with the moli headless browser). The first sync takes a few minutes; later ones only look up new places."
                            }
                        }
                        MSwitch {
                            anchors.right: parent.right
                            anchors.verticalCenter: parent.verticalCenter
                            checked: win.backend.fetchDetails
                            onToggled: (on) => win.backend.setFetchDetails(on)
                        }
                    }
                    Row {
                        visible: win.backend.fetchDetails && !win.backend.moliInstalled
                        x: 62
                        spacing: 12
                        Text { text: "moli isn't installed (about 110 MB)."; color: win.cs.error; font.pixelSize: Theme.body; anchors.verticalCenter: parent.verticalCenter }
                        PillButton { kind: "tonal"; h: 36; icon: win.ic.download; text: "Install moli"; enabled_: !win.busy; onClicked: win.backend.installMoli() }
                    }
                }
            }
            Panel {
                visible: win.backend.canSchedule
                Column {
                    width: parent.width
                    spacing: 14
                    Item {
                        width: parent.width
                        height: Math.max(48, autoCol.implicitHeight)
                        Badge { icon: win.ic.schedule }
                        Column {
                            id: autoCol
                            x: 62
                            width: parent.width - 62
                            spacing: 4
                            Text { text: "Automatic sync"; color: win.cs.fgSurface; font.pixelSize: Theme.titleMedium; font.weight: Font.Bold }
                            Body {
                                width: parent.width
                                text: "Syncs in the background, even when this window is closed. If a sync can't run (offline, on battery or an error), it's tried again an hour later."
                            }
                        }
                    }
                    Flow {
                        x: 62
                        width: parent.width - 62
                        spacing: 16
                        ConnectedButtonGroup {
                            segments: [{ value: "off", label: "Off" }, { value: "hourly", label: "Hourly" },
                                       { value: "daily", label: "Daily" }, { value: "weekly", label: "Weekly" }]
                            selected: win.backend.autoInterval
                            onChanged: (v) => win.backend.setAutoInterval(v)
                        }
                        ConnectedButtonGroup {
                            visible: win.backend.autoInterval === "weekly"
                            segments: ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"].map((d, i) => ({ value: String(i), label: d }))
                            selected: win.backend.autoDay
                            onChanged: (v) => win.backend.setAutoDay(v)
                        }
                        PillButton {
                            id: timeButton
                            visible: win.backend.autoInterval === "daily" || win.backend.autoInterval === "weekly"
                            kind: "outlined"; h: 44
                            icon: win.ic.schedule; text: "at " + win.backend.autoTime
                            onClicked: timePicker.open()
                            Popup {
                                id: timePicker
                                objectName: "timePicker"
                                margins: 12          // stay inside the window (it moves up when there is no room below)
                                y: timeButton.height + 6
                                padding: 16
                                readonly property int hour: parseInt(win.backend.autoTime.split(":")[0])
                                readonly property string minute: win.backend.autoTime.split(":")[1]
                                function pick(h, m) {
                                    win.backend.setAutoTime((h < 10 ? "0" : "") + h + ":" + m)
                                }
                                background: Rectangle { radius: Theme.xl; color: win.cs.surfaceContainerHigh }
                                contentItem: Column {
                                    spacing: 12
                                    Text { text: "Hour"; color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.bodySmall + 1 }
                                    Grid {
                                        columns: 6
                                        spacing: 6
                                        Repeater {
                                            model: 24
                                            delegate: Rectangle {
                                                id: hourCell
                                                required property int index
                                                readonly property bool on: index === timePicker.hour
                                                width: 48; height: 40
                                                radius: on ? Theme.md : height / 2
                                                color: on ? win.cs.primary : "transparent"
                                                Behavior on radius { NumberAnimation { duration: 200; easing.type: Easing.OutCubic } }
                                                Text {
                                                    anchors.centerIn: parent
                                                    text: (hourCell.index < 10 ? "0" : "") + hourCell.index
                                                    color: hourCell.on ? win.cs.fgPrimary : win.cs.fgSurface
                                                    font.pixelSize: Theme.body
                                                }
                                                StateLayer { tint: win.cs.fgSurface; hovered: hourArea.containsMouse; pressed: hourArea.pressed }
                                                MouseArea {
                                                    id: hourArea
                                                    anchors.fill: parent
                                                    hoverEnabled: true
                                                    cursorShape: Qt.PointingHandCursor
                                                    onClicked: timePicker.pick(hourCell.index, timePicker.minute)
                                                }
                                            }
                                        }
                                    }
                                    Text { text: "Minute"; color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.bodySmall + 1 }
                                    ConnectedButtonGroup {
                                        segments: ["00", "15", "30", "45"].map((m) => ({ value: m, label: ":" + m }))
                                        selected: timePicker.minute
                                        onChanged: (v) => timePicker.pick(timePicker.hour, v)
                                    }
                                }
                            }
                        }
                        Row {
                            spacing: 12
                            height: 44
                            opacity: win.backend.autoInterval === "off" ? .5 : 1
                            MSwitch {
                                anchors.verticalCenter: parent.verticalCenter
                                checked: win.backend.autoAcOnly
                                onToggled: (on) => win.backend.setAutoAcOnly(on)
                            }
                            Text {
                                anchors.verticalCenter: parent.verticalCenter
                                text: "Only when plugged in"
                                color: win.cs.fgSurface; font.pixelSize: Theme.body
                            }
                        }
                    }
                    Text {
                        visible: text !== ""
                        x: 62
                        width: parent.width - 62
                        wrapMode: Text.Wrap
                        text: win.backend.autoStatus.replace(/^⚠ /, "")
                        color: win.backend.autoStatus.indexOf("⚠") >= 0 ? win.cs.error : win.cs.fgSurfaceVariant
                        font.pixelSize: Theme.bodySmall + 1
                    }
                }
            }
            Flow {
                width: parent.width
                spacing: 12
                PillButton {
                    kind: "outlined"; h: 52
                    icon: win.ic.preview; text: "Dry run"
                    enabled_: !win.busy
                    onClicked: win.backend.dryRun()
                }
                PillButton {
                    h: 52
                    icon: win.ic.sync; text: "Sync now"
                    enabled_: !win.busy
                    onClicked: win.backend.sync()
                }
                PillButton {
                    visible: win.busy
                    kind: "text"; h: 52
                    icon: win.ic.stop; text: "Stop"
                    onClicked: win.backend.cancel()
                }
            }
            // progress
            Column {
                width: parent.width
                spacing: 10
                visible: win.backend.status !== ""
                Row {
                    spacing: 12
                    LoadingShape { visible: win.busy; size: 28 }
                    Icon {
                        visible: !win.busy; size: 24
                        icon: win.backend.status.startsWith("⚠") || win.backend.status === "Stopped" ? win.ic.warning : win.ic.check
                        color: win.backend.status.startsWith("⚠") ? win.cs.error : win.cs.primary
                    }
                    Text {
                        width: Math.min(implicitWidth, parent.parent.width - 40)
                        wrapMode: Text.Wrap
                        text: win.backend.status.replace(/^⚠ /, "")
                        color: win.cs.fgSurface; font.pixelSize: Theme.body + 1; font.weight: Font.DemiBold
                        anchors.verticalCenter: parent.verticalCenter
                    }
                }
                // linear progress: track and indicator with a gap, Expressive style; sweeps when indeterminate
                Item {
                    visible: win.busy
                    width: parent.width; height: 6
                    readonly property bool indeterminate: win.backend.progress < 0
                    property real sweep: 0
                    NumberAnimation on sweep { from: 0; to: 1; duration: 1400; loops: Animation.Infinite; running: parent.visible && parent.indeterminate }
                    readonly property real a: indeterminate ? Math.max(0, sweep * 1.4 - .4) * width : 0
                    readonly property real b: indeterminate ? Math.min(1, sweep * 1.4) * width : Math.max(0, Math.min(1, win.backend.progress)) * width
                    Rectangle { x: parent.a; width: Math.max(0, parent.b - parent.a); height: 6; radius: 3; color: win.cs.primary
                        Behavior on width { enabled: !parent.parent.indeterminate; NumberAnimation { duration: Theme.effects } } }
                    Rectangle { x: parent.b + 4; width: Math.max(0, parent.width - parent.b - 4); height: 6; radius: 3; color: win.cs.secondaryContainer }
                    Rectangle { visible: parent.a > 4; width: parent.a - 4; height: 6; radius: 3; color: win.cs.secondaryContainer }
                }
            }
            // log: fills the rest of the window
            Rectangle {
                width: parent.width
                height: Math.max(240, flick.height - y - 2 * loader.y)
                radius: Theme.xl
                color: win.cs.surfaceContainerLow
                Text {
                    visible: win.backend.log === ""
                    anchors.centerIn: parent
                    text: "Run a dry run to see what would change."
                    color: win.cs.fgSurfaceVariant; font.pixelSize: Theme.body
                }
                Flickable {
                    id: logView
                    anchors.fill: parent
                    anchors.margins: 18
                    contentHeight: logText.paintedHeight
                    clip: true
                    boundsBehavior: Flickable.StopAtBounds
                    ScrollBar.vertical: ScrollBar {}
                    TextEdit {
                        id: logText
                        width: logView.width - 12
                        readOnly: true
                        selectByMouse: true
                        wrapMode: TextEdit.Wrap
                        text: win.backend.log
                        color: win.cs.fgSurface
                        selectionColor: win.cs.primary
                        font.family: "monospace"
                        font.pixelSize: 12
                        onTextChanged: logView.contentY = Math.max(0, paintedHeight - logView.height)
                    }
                }
            }
        }
    }
}
