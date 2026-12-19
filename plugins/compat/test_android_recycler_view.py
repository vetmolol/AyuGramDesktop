import unittest

from android_views import RecyclerView, View


class RecyclerViewTests(unittest.TestCase):
	class Adapter(RecyclerView.Adapter):
		def __init__(self, values):
			# Android-style plugin adapters may not call the Python base constructor.
			self.values = list(values)
			self.binds = []

		def getItemCount(self):
			return len(self.values)

		def onCreateViewHolder(self, _parent, _view_type):
			return RecyclerView.ViewHolder(View())

		def onBindViewHolder(self, holder, position):
			holder.itemView.value = self.values[position]
			self.binds.append((position, self.values[position]))

	@staticmethod
	def child_values(recycler):
		return [child.value for child in recycler.children]

	def test_adapter_materializes_and_binds_initial_items_without_super_init(self):
		recycler = RecyclerView()
		adapter = self.Adapter(["a", "b"])
		recycler.setAdapter(adapter)

		self.assertEqual(self.child_values(recycler), ["a", "b"])
		self.assertEqual(adapter.binds, [(0, "a"), (1, "b")])
		self.assertIs(recycler.children[0]._parent, recycler)

	def test_item_changed_rebinds_only_requested_holder(self):
		recycler = RecyclerView()
		adapter = self.Adapter(["a", "b", "c"])
		recycler.setAdapter(adapter)
		adapter.binds.clear()
		adapter.values[1] = "updated"

		adapter.notifyItemChanged(1, "payload")

		self.assertEqual(adapter.binds, [(1, "updated")])
		self.assertEqual(self.child_values(recycler), ["a", "updated", "c"])

	def test_range_insert_remove_and_move_refresh_the_view_hierarchy(self):
		recycler = RecyclerView()
		adapter = self.Adapter(["a", "c"])
		recycler.setAdapter(adapter)

		adapter.values.insert(1, "b")
		adapter.notifyItemRangeInserted(1, 1)
		self.assertEqual(self.child_values(recycler), ["a", "b", "c"])

		adapter.values.pop(0)
		adapter.notifyItemRemoved(0)
		self.assertEqual(self.child_values(recycler), ["b", "c"])

		adapter.values[:] = ["c", "b"]
		adapter.notifyItemMoved(1, 0)
		self.assertEqual(self.child_values(recycler), ["c", "b"])

	def test_replacing_adapter_unregisters_old_observer(self):
		recycler = RecyclerView()
		old_adapter = self.Adapter(["old"])
		new_adapter = self.Adapter(["new"])
		recycler.setAdapter(old_adapter)
		recycler.setAdapter(new_adapter)
		old_adapter.values[:] = ["stale"]

		old_adapter.notifyDataSetChanged()

		self.assertEqual(old_adapter._observers, [])
		self.assertEqual(self.child_values(recycler), ["new"])

	def test_item_count_limit_is_enforced_before_materialization(self):
		recycler = RecyclerView()
		adapter = self.Adapter(range(513))

		with self.assertRaisesRegex(ValueError, "between 0 and 512"):
			recycler.setAdapter(adapter)
		self.assertEqual(recycler.children, [])


if __name__ == "__main__":
	unittest.main()
