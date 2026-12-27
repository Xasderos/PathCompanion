"""Icono en la barra del escritorio (StatusNotifierItem), con su menú, mientras la aplicación está en marcha.

Solo habla con la barra por el bus de sesión local. Si no hay barra compatible, no hace nada.
"""
from gi.repository import Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM_PATH = "/StatusNotifierItem"
MENU_PATH = "/MenuBar"
INTERFACE = """<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <property name="Menu" type="o" access="read"/>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
# El menú lo dibuja la barra: aquí solo se le dice qué opciones tiene y se atiende la que se pulse.
MENU_INTERFACE = """<node><interface name="com.canonical.dbusmenu">
  <property name="Version" type="u" access="read"/>
  <property name="TextDirection" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconThemePath" type="as" access="read"/>
  <method name="GetLayout"><arg type="i" direction="in"/><arg type="i" direction="in"/><arg type="as" direction="in"/>
    <arg type="u" direction="out"/><arg type="(ia{sv}av)" direction="out"/></method>
  <method name="GetGroupProperties"><arg type="ai" direction="in"/><arg type="as" direction="in"/>
    <arg type="a(ia{sv})" direction="out"/></method>
  <method name="GetProperty"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="out"/></method>
  <method name="Event"><arg type="i" direction="in"/><arg type="s" direction="in"/><arg type="v" direction="in"/>
    <arg type="u" direction="in"/></method>
  <method name="EventGroup"><arg type="a(isvu)" direction="in"/><arg type="ai" direction="out"/></method>
  <method name="AboutToShow"><arg type="i" direction="in"/><arg type="b" direction="out"/></method>
  <method name="AboutToShowGroup"><arg type="ai" direction="in"/><arg type="ai" direction="out"/>
    <arg type="ai" direction="out"/></method>
  <signal name="ItemsPropertiesUpdated"><arg type="a(ia{sv})"/><arg type="a(ias)"/></signal>
  <signal name="LayoutUpdated"><arg type="u"/><arg type="i"/></signal>
</interface></node>"""
PROPERTIES = {
    "Category": GLib.Variant("s", "ApplicationStatus"),
    "Id": GLib.Variant("s", "pathcompanion"),
    "Title": GLib.Variant("s", "PathCompanion"),
    "Status": GLib.Variant("s", "Active"),
    "IconName": GLib.Variant("s", "io.github.pathcompanion"),
    "ItemIsMenu": GLib.Variant("b", False),
    "Menu": GLib.Variant("o", MENU_PATH),
}
MENU_PROPERTIES = {
    "Version": GLib.Variant("u", 3),
    "TextDirection": GLib.Variant("s", "ltr"),
    "Status": GLib.Variant("s", "normal"),
    "IconThemePath": GLib.Variant("as", []),
}


class TrayMenu:
    """Menú fijo del icono. Cada opción es (texto, función), o None para un separador."""

    def __init__(self, entries):
        self._actions = {}
        # Todas las propiedades se envían siempre, aunque la barra pida solo algunas: el protocolo lo admite.
        self._items = {0: {"children-display": GLib.Variant("s", "submenu")}}
        for number, entry in enumerate(entries, 1):
            if entry:
                text, self._actions[number] = entry
                # Un guion bajo marcaría la tecla de acceso.
                self._items[number] = {"label": GLib.Variant("s", text.replace("_", "__")),
                                       "enabled": GLib.Variant("b", True), "visible": GLib.Variant("b", True)}
            else:
                self._items[number] = {"type": GLib.Variant("s", "separator"), "visible": GLib.Variant("b", True)}

    def called(self, _connection, _sender, _path, _interface, method, parameters, invocation):
        arguments = parameters.unpack()
        events = []
        if method == "GetLayout":
            parent, depth, _names = arguments
            if parent not in self._items:
                return self._unknown(invocation)
            children = [GLib.Variant("(ia{sv}av)", (number, item, [])) for number, item in self._items.items()
                        if number] if parent == 0 and depth else []
            reply = GLib.Variant("(u(ia{sv}av))", (1, (parent, self._items[parent], children)))
        elif method == "GetGroupProperties":
            wanted = arguments[0] or self._items
            reply = GLib.Variant("(a(ia{sv}))", ([(n, self._items[n]) for n in wanted if n in self._items],))
        elif method == "GetProperty":
            value = self._items.get(arguments[0], {}).get(arguments[1])
            if value is None:
                return self._unknown(invocation)
            reply = GLib.Variant("(v)", (value,))
        elif method == "Event":
            events, reply = [arguments], None
        elif method == "EventGroup":
            events = arguments[0]
            reply = GLib.Variant("(ai)", ([event[0] for event in events if event[0] not in self._items],))
        elif method == "AboutToShow":
            reply = GLib.Variant("(b)", (False,))
        else:  # AboutToShowGroup
            reply = GLib.Variant("(aiai)", ([], []))
        invocation.return_value(reply)
        for number, kind, *_ in events:
            if kind == "clicked" and number in self._actions:
                self._actions[number]()

    @staticmethod
    def _unknown(invocation):
        invocation.return_dbus_error("org.freedesktop.DBus.Error.InvalidArgs", "Unknown menu item or property")


def show_tray_icon(connection, on_activate, entries):
    def called(_connection, _sender, _path, _interface, method, _parameters, invocation):
        invocation.return_value(None)
        if method != "Scroll":
            on_activate()

    def read(_connection, _sender, _path, _interface, name):
        return PROPERTIES[name]

    def bar_appeared(connection, _name, _owner):
        connection.call(WATCHER, "/StatusNotifierWatcher", WATCHER, "RegisterStatusNotifierItem",
                        GLib.Variant("(s)", (connection.get_unique_name(),)), None,
                        Gio.DBusCallFlags.NONE, -1, None, registered)

    def registered(connection, result):
        try:
            connection.call_finish(result)
        except GLib.Error:
            pass  # sin icono, pero la aplicación sigue funcionando

    connection.register_object(MENU_PATH, Gio.DBusNodeInfo.new_for_xml(MENU_INTERFACE).interfaces[0],
                               TrayMenu(entries).called, lambda *arguments: MENU_PROPERTIES[arguments[-1]], None)
    connection.register_object(ITEM_PATH, Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0], called, read, None)
    # También se registra de nuevo si la barra se reinicia.
    Gio.bus_watch_name_on_connection(connection, WATCHER, Gio.BusNameWatcherFlags.NONE, bar_appeared, None)
