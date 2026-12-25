"""Icono en la barra del escritorio (StatusNotifierItem) mientras la aplicación está en marcha.

Solo habla con la barra por el bus de sesión local. Si no hay barra compatible, no hace nada.
"""
from gi.repository import Gio, GLib

WATCHER = "org.kde.StatusNotifierWatcher"
ITEM_PATH = "/StatusNotifierItem"
INTERFACE = """<node><interface name="org.kde.StatusNotifierItem">
  <property name="Category" type="s" access="read"/>
  <property name="Id" type="s" access="read"/>
  <property name="Title" type="s" access="read"/>
  <property name="Status" type="s" access="read"/>
  <property name="IconName" type="s" access="read"/>
  <property name="ItemIsMenu" type="b" access="read"/>
  <method name="Activate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="SecondaryActivate"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="ContextMenu"><arg type="i" direction="in"/><arg type="i" direction="in"/></method>
  <method name="Scroll"><arg type="i" direction="in"/><arg type="s" direction="in"/></method>
</interface></node>"""
PROPERTIES = {
    "Category": GLib.Variant("s", "ApplicationStatus"),
    "Id": GLib.Variant("s", "pathcompanion"),
    "Title": GLib.Variant("s", "PathCompanion"),
    "Status": GLib.Variant("s", "Active"),
    "IconName": GLib.Variant("s", "io.github.pathcompanion"),
    "ItemIsMenu": GLib.Variant("b", False),
}


def show_tray_icon(connection, on_activate):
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

    connection.register_object(ITEM_PATH, Gio.DBusNodeInfo.new_for_xml(INTERFACE).interfaces[0], called, read, None)
    # También se registra de nuevo si la barra se reinicia.
    Gio.bus_watch_name_on_connection(connection, WATCHER, Gio.BusNameWatcherFlags.NONE, bar_appeared, None)
