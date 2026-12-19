import unittest

from android_views import ArrayAdapter, BaseAdapter, ListView, Spinner, TextView


class AdapterViewTests(unittest.TestCase):
	def test_array_adapter_loads_resource_array_and_exposes_dropdown_views(self):
		class Resources:
			def getStringArray(self, resource):
				self.resource = resource
				return ["first", "second"]
		class Context:
			def __init__(self): self.resources = Resources()
			def getResources(self): return self.resources

		context = Context()
		adapter = ArrayAdapter.createFromResource(context, 17, 23)
		spinner = Spinner(context)
		spinner.setAdapter(adapter)

		self.assertEqual(context.resources.resource, 17)
		self.assertEqual(adapter.resource, 23)
		self.assertEqual([child.text for child in spinner.children],
			["first", "second"])
		self.assertEqual(adapter.getPosition("second"), 1)
		self.assertEqual(adapter.getDropDownView(0).text, "first")

	def test_array_adapter_materializes_list_and_rebinds_after_mutation(self):
		adapter = ArrayAdapter(None, objects=["one"])
		list_view = ListView()
		list_view.setAdapter(adapter)
		self.assertEqual([child.text for child in list_view.children], ["one"])

		adapter.addAll(["two", "three"])

		self.assertEqual([child.text for child in list_view.children],
			["one", "two", "three"])
		adapter.insert("zero", 0)
		self.assertEqual([child.text for child in list_view.children],
			["zero", "one", "two", "three"])
		adapter.remove("two")
		self.assertEqual([child.text for child in list_view.children],
			["zero", "one", "three"])
		adapter.clear()
		self.assertEqual(list_view.children, [])

	def test_base_adapter_subclass_without_super_init_renders_and_notifies(self):
		class Adapter(BaseAdapter):
			def __init__(self): self.values = ["before"]
			def getCount(self): return len(self.values)
			def getView(self, position, convert_view=None, parent=None):
				view = convert_view or TextView(parent.context)
				view.setText(self.values[position])
				return view

		adapter = Adapter()
		spinner = Spinner()
		spinner.setAdapter(adapter)
		adapter.values[:] = ["after", "added"]
		adapter.notifyDataSetChanged()

		self.assertEqual([child.text for child in spinner.children], ["after", "added"])

	def test_item_click_uses_bound_view_and_adapter_item_id(self):
		class Adapter(BaseAdapter):
			def getCount(self): return 1
			def getItemId(self, _position): return 42
			def getView(self, _position, _convert_view=None, parent=None):
				return TextView(parent.context)

		class Listener:
			def __init__(self): self.call = None
			def onItemClick(self, parent, view, position, item_id):
				self.call = parent, view, position, item_id

		list_view = ListView()
		list_view.setAdapter(Adapter())
		listener = Listener()
		list_view.setOnItemClickListener(listener)

		self.assertTrue(list_view.performItemClick(position=0))
		self.assertEqual(listener.call,
			(list_view, list_view.children[0], 0, 42))

	def test_replacing_adapter_unregisters_observer(self):
		old_adapter = ArrayAdapter(None, objects=["old"])
		new_adapter = ArrayAdapter(None, objects=["new"])
		list_view = ListView()
		list_view.setAdapter(old_adapter)
		list_view.setAdapter(new_adapter)
		old_adapter.add("stale")

		self.assertEqual(old_adapter._observers, [])
		self.assertEqual([child.text for child in list_view.children], ["new"])


if __name__ == "__main__":
	unittest.main()
