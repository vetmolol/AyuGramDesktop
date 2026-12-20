import unittest

from hook_utils import (find_class, get_constructor, get_field, get_method,
    get_private_field, get_static_private_field, set_private_field,
    set_static_private_field)


class HookUtilsCompatibilityTests(unittest.TestCase):
    def test_reflection_helpers_accept_sdk_keyword_names(self):
        class Sample:
            field = 1

            def __init__(self, value=None):
                self.field = 1 if value is None else value

            def method(self, value):
                return value

        value = Sample(2)
        self.assertIsNotNone(find_class(class_name="builtins.str"))
        self.assertIsNotNone(get_field(clazz=Sample, field_name="field"))
        self.assertIsNotNone(get_method(clazz=Sample, method_name="method"))
        self.assertIsNotNone(get_constructor(clazz=Sample))
        self.assertTrue(set_private_field(obj=value, field_name="field",
            new_value=3))
        self.assertEqual(value.field, 3)

    def test_java_class_proxy_supports_instance_and_constructor_checks(self):
        from android_telegram import install_modules
        install_modules()

        string_class = find_class("java.lang.String")
        value = string_class("desktop")
        self.assertTrue(isinstance(value, string_class))
        self.assertEqual(string_class.getName(), "java.lang.String")
        self.assertIsNotNone(get_constructor(string_class))

    def test_tl_profile_tab_types_work_with_plugin_isinstance_checks(self):
        from android_telegram import install_modules
        install_modules()

        gifts_class = find_class("org.telegram.tgnet.TLRPC$TL_profileTabGifts")
        posts_class = find_class("org.telegram.tgnet.TLRPC$TL_profileTabPosts")
        self.assertTrue(isinstance(gifts_class(), gifts_class))
        self.assertTrue(isinstance(posts_class(), posts_class))

    def test_private_field_helpers_match_documented_missing_field_results(self):
        class Parent:
            _private_value = "inherited"

        class Child(Parent):
            __slots__ = ()

        value = Child()
        self.assertEqual(get_private_field(value, "_private_value"),
            "inherited")
        self.assertIsNone(get_private_field(value, "missing"))
        self.assertTrue(set_private_field(value, "_private_value", "updated"))
        self.assertEqual(value._private_value, "updated")
        self.assertFalse(set_private_field(value, "missing", "value"))
        self.assertIsNone(get_private_field(3, "missing"))
        self.assertFalse(set_private_field(3, "missing", "value"))

    def test_static_private_field_helpers_use_class_and_missing_contract(self):
        class Holder:
            _private_value = 7

        self.assertEqual(get_static_private_field(Holder, "_private_value"), 7)
        self.assertIsNone(get_static_private_field(Holder, "missing"))
        self.assertTrue(set_static_private_field(Holder, "_private_value", 9))
        self.assertEqual(Holder._private_value, 9)
        self.assertFalse(set_static_private_field(Holder, "missing", 9))

    def test_private_field_helpers_validate_field_names(self):
        for operation in (get_private_field, get_static_private_field):
            with self.assertRaises(TypeError):
                operation(object(), "")
        for operation in (set_private_field, set_static_private_field):
            with self.assertRaises(TypeError):
                operation(object(), None, 1)


if __name__ == "__main__":
    unittest.main()
