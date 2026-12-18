import unittest

from hook_utils import (get_private_field, get_static_private_field,
    set_private_field, set_static_private_field)


class HookUtilsCompatibilityTests(unittest.TestCase):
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
