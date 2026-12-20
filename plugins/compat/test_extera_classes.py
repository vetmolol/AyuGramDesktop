import unittest

from android_telegram import install_modules
install_modules()

from extera_utils.classes import (
	Base, JHelper, java_subclass, jfield, jgetmethod, jsetmethod, jmethod,
	ClassInterceptor, JField, JMvelMethod, PyObj, class_proxy, jMVELmethod,
	joverload, joverride,
)
from java.util import ArrayList


class ExteraClassesTests(unittest.TestCase):
	def test_pyobj_create_wraps_python_object(self):
		value = {"plugin": "test"}
		java_instance = PyObj.create(value)
		peer = PyObj.from_java(java_instance)
		self.assertIs(peer.obj, value)
		self.assertIs(peer.java, java_instance)
		peer.jrelease()

	def test_build_vars_expose_bridge_app_version(self):
		from org.telegram.messenger import BuildVars

		self.assertEqual(BuildVars.BUILD_VERSION_STRING, "12.9.0")
		self.assertEqual(BuildVars.APP_VERSION, "12.9.0")
		self.assertEqual(BuildVars.BUILD_VERSION, 120900)

	def test_sdk_version_module_exposes_desktop_compatibility_markers(self):
		import _sdk_version

		self.assertEqual(_sdk_version.__version__, "1.4.6.5")
		self.assertEqual(_sdk_version.version, (1, 4, 6, 5))
		self.assertEqual(_sdk_version.X.BUILD_VERSION, 66999)
		self.assertIsNone(_sdk_version.Z.c())
		self.assertIsNone(_sdk_version.SafeModeImporter.c())
		self.assertTrue(_sdk_version.__start__())

	def test_managed_peer_wraps_python_backed_base_and_calls_parent(self):
		@java_subclass(ArrayList)
		class CountingList(Base):
			added = jfield("int", default=0)

			@joverload("add", ["java.lang.Object"])
			def add_item(self, value):
				self.added += 1
				return super().add_item(value)

		peer = CountingList.new_instance(4)
		self.assertTrue(peer.add("one"))
		self.assertTrue(peer.java.add("two"))
		self.assertEqual(peer.added, 2)
		self.assertEqual(peer.java.added, 2)
		self.assertEqual(list(peer.java), ["one", "two"])
		self.assertIs(CountingList.from_java(peer.java), peer)
		raw_instance = peer.java
		self.assertTrue(peer.jrelease())
		self.assertIsNot(CountingList.from_java(raw_instance), peer)
		with self.assertRaises(ValueError):
			CountingList.new_instance(-1)

	def test_on_post_init_runs_after_construction_and_super_is_safe(self):
		@java_subclass(ArrayList)
		class PostInitializedList(Base):
			def on_post_init(self, *args):
				self.constructor_args = args
				super().on_post_init(*args)

		peer = PostInitializedList.new_instance(3)
		self.assertEqual(peer.constructor_args, (3,))
		self.assertIsNone(Base().on_post_init())

	def test_desktop_proxy_generates_extra_methods_and_constructor_hooks(self):
		from extera_utils.classes import jconstructor, jpreconstructor
		class Parent:
			def __init__(self, capacity):
				self.parent_capacity = capacity

		@java_subclass(Parent)
		class BuiltList(Base):
			capacity = jfield("int", default=-1)

			@jpreconstructor(["int"])
			def normalize_capacity(cls, capacity):
				return [max(0, capacity)]

			@jpreconstructor(["java.lang.Object"])
			def normalize_object(cls, value):
				return ["object"]

			@jpreconstructor(["java.lang.String"])
			def normalize_string(cls, value):
				return [value.strip()]

			@jconstructor(["int"])
			def remember_capacity(self, capacity):
				self.capacity = capacity

			@jmethod("description", "java.lang.String", [])
			def describe(self):
				return f"capacity={self.capacity}"

			@jmethod("select", "java.lang.String", ["java.lang.Object"])
			def select_object(self, value):
				return "object"

			@jmethod("select", "java.lang.String", ["java.lang.String"])
			def select_string(self, value):
				return "string"

		peer = BuiltList.new_instance(-4)
		self.assertEqual(peer.capacity, 0)
		self.assertEqual(peer.java.capacity, 0)
		self.assertEqual(peer.java.parent_capacity, 0)
		self.assertEqual(peer.java.description(), "capacity=0")
		self.assertEqual(peer.java.select("text"), "string")
		self.assertEqual(peer.java.select(42), "object")
		string_peer = BuiltList.new_instance("  name  ")
		self.assertEqual(string_peer.java.parent_capacity, "name")

	def test_base_on_pre_init_rewrites_constructor_arguments(self):
		class Parent:
			def __init__(self, value):
				self.value = value

		@java_subclass(Parent)
		class Initialized(Base):
			@classmethod
			def on_pre_init(cls, value):
				return [value.strip().upper()]

		peer = Initialized.new_instance("  ayu  ")
		self.assertEqual(peer.java.value, "AYU")

		proxy = class_proxy(Parent, fn=lambda *args: None,
			interceptor=Initialized)
		proxied = proxy("  gram  ")
		self.assertEqual(proxied.value, "GRAM")

	def test_decorators_keep_signature_metadata_and_aliases(self):
		@java_subclass(ArrayList)
		class Example(Base):
			@joverride("size")
			def size_override(self):
				return 0

			@jmethod("countItems", "int", [])
			def count_items(self):
				return len(self.java)

			@jmethod()
			def count_label(self, count: int) -> str:
				return str(count)

		specs = dict(Example._resolved_jmethods())
		self.assertEqual(specs["size_override"].java_name, "size")
		self.assertEqual(specs["count_items"].java_name, "countItems")
		self.assertEqual(specs["count_label"].arg_types, ("int",))
		self.assertEqual(specs["count_label"].return_type, "java.lang.String")
		self.assertIs(JHelper.Overload, joverload)

	def test_jfield_accessors_match_desktop_peer_values(self):
		@java_subclass(ArrayList)
		class Accessors(Base):
			count = jfield("int", default=4, methods=[
				jgetmethod(), jsetmethod()])

		peer = Accessors.new_instance()
		self.assertEqual(peer.getCount(), 4)
		self.assertEqual(peer.java.getCount(), 4)
		peer.setCount(9)
		self.assertEqual(peer.count, 9)
		peer.java.setCount(12)
		self.assertEqual(peer.count, 12)

	def test_sdk_public_field_and_mvel_descriptor_names(self):
		class Holder:
			value = JField("int", default=4)
		self.assertEqual(Holder().value, 4)
		self.assertIsInstance(jMVELmethod(code="return 1;"), JMvelMethod)

	def test_class_proxy_intercepts_python_backed_desktop_methods(self):
		calls = []
		def intercept(instance, method_name, *args):
			calls.append((instance, method_name, args))
			return "intercepted"
		Proxy = class_proxy(ArrayList, fn=intercept, methods=["add"])
		value = Proxy()
		self.assertEqual(value.add("one"), "intercepted")
		self.assertEqual(calls, [(value, "add", ("one",))])

	def test_jvoid_is_available_as_a_non_instantiable_return_type(self):
		from java import jarray, jvoid
		from extera_utils.classes import jvoid as classes_jvoid
		from java.lang import Void
		self.assertIs(classes_jvoid, jvoid)
		self.assertIs(Void.TYPE, type(None))
		with self.assertRaisesRegex(TypeError, "cannot be instantiated"):
			jvoid()
		with self.assertRaisesRegex(TypeError, "array component type"):
			jarray(jvoid)

		class Managed(Base):
			@jmethod(return_type=jvoid)
			def close(self):
				pass
		self.assertIs(Managed.close.__extera_class_methods__[0].return_type,
			jvoid)

	def test_class_proxy_interceptor_falls_through_to_python_parent(self):
		class Interceptor:
			pass
		Proxy = class_proxy(ArrayList, interceptor=Interceptor(), methods=["add"])
		value = Proxy()
		self.assertTrue(value.add("one"))
		self.assertEqual(list(value), ["one"])

	def test_class_proxy_accepts_managed_base_interceptor_class(self):
		class Managed(Base):
			@joverride("size")
			def size_override(self):
				return 42
		Proxy = class_proxy(ArrayList, interceptor=Managed)
		self.assertTrue(issubclass(Proxy, ArrayList))
		value = Proxy.newInstance()
		self.assertEqual(value.size(), 42)
		self.assertIsNotNone(value._extera_peer_owner)
		value._extera_peer_owner.jrelease()

	def test_plugin_unload_releases_managed_class_proxy_peers(self):
		import tempfile
		from pathlib import Path
		from runtime import PluginRuntime
		from extera_utils.classes import get_peer

		with tempfile.TemporaryDirectory() as directory:
			path = Path(directory) / "managed_peer.plugin"
			path.write_text('''
__id__ = "managed_peer"
__name__ = "Managed Peer"
from base_plugin import BasePlugin
from extera_utils.classes import Base, java_subclass, jfield
from java.util import ArrayList
@java_subclass(ArrayList)
class Peer(Base):
	value = jfield("int", default=7)
class Plugin(BasePlugin):
	def on_plugin_load(self):
		self.peer = Peer.new_instance()
		self.java_peer = self.peer.java
''', encoding="utf-8")
			runtime = PluginRuntime()
			try:
				runtime.load(path)
				plugin = runtime._plugins["managed_peer"][0]
				peer, java_peer = plugin.peer, plugin.java_peer
				self.assertIs(get_peer(java_peer), peer)
				runtime.unload("managed_peer")
				self.assertIsNone(get_peer(java_peer))
				self.assertIs(peer.java, peer)
			finally:
				runtime.close()


	def test_mvel_methods_run_on_desktop_proxies(self):
		from extera_utils.classes import jMVELmethod, jMVELoverride

		@java_subclass(ArrayList)
		class Example(Base):
			calls = jfield("int", default=0)
			label = jMVELmethod(return_type="java.lang.String",
				arguments=[("prefix", "java.lang.String"), ("value", "int")],
				code='return prefix + ": value=" + value;')
			add = jMVELoverride(
				arguments=[("value", "java.lang.Object")],
				code="calls = calls + 1; return SUPER_add(value);")

		peer = Example.new_instance()
		self.assertEqual(peer.label("item", 7), "item: value=7")
		self.assertEqual(peer.java.label("item", 8), "item: value=8")
		self.assertTrue(peer.add("one"))
		self.assertTrue(peer.java.add("two"))
		self.assertEqual(peer.calls, 2)
		self.assertEqual(list(peer.java), ["one", "two"])


if __name__ == "__main__":
	unittest.main()
