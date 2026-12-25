import sys

with open('packages/notifications/mur_notifications/service.py', 'r', encoding='utf-8') as f:
    lines = f.readlines()

# Insertar después de la línea 47 (índice 46, self._pref_cache)
insert_after = 46  # línea 47 (0-indexed 46)

new_lines = [
    "        # Suscribirse a eventos del bus para crear notificaciones automáticamente\n",
    "        if bus is not None:\n",
    "            bus.subscribe(\"collab.accepted\", self._on_collab_accepted)\n",
    "            bus.subscribe(\"collab.delivery_verified\", self._on_delivery_verified)\n",
    "            bus.subscribe(\"task.completed\", self._on_task_completed)\n",
    "            bus.subscribe(\"task.failed\", self._on_task_failed)\n",
]

# Insertar después de la línea con self._pref_cache
for i, line in enumerate(lines):
    if 'self._pref_cache: dict[str, str] | None = None' in line:
        insert_pos = i + 1
        break

for j, new_line in enumerate(new_lines):
    lines.insert(insert_pos + j, new_line)

with open('packages/notifications/mur_notifications/service.py', 'w', encoding='utf-8') as f:
    f.writelines(lines)

print('Inserción exitosa')
