/* Drag-to-reorder for admin lists that have an editable "order" column.
   Drag a row by the handle; the order numbers are rewritten 1, 2, 3 ...
   Then press Save. The numbers can also be typed by hand. */
(function () {
  'use strict';
  document.addEventListener('DOMContentLoaded', function () {
    var table = document.getElementById('result_list');
    if (!table || !table.tBodies.length) { return; }
    var tbody = table.tBodies[0];
    var dragged = null;

    function orderInput(row) { return row.querySelector('input[name$="-order"]'); }

    function renumber() {
      var n = 1;
      Array.prototype.forEach.call(tbody.rows, function (row) {
        var input = orderInput(row);
        if (input) { input.value = n++; }
      });
      var note = document.getElementById('reorder-note');
      if (note) { note.style.display = 'block'; }
    }

    var rows = Array.prototype.filter.call(tbody.rows, orderInput);
    if (!rows.length) { return; }

    var note = document.createElement('p');
    note.id = 'reorder-note';
    note.textContent = 'Drag the \u2630 handles to reorder, then click Save.';
    note.style.cssText = 'margin:0 0 10px;padding:8px 12px;background:#fff8e5;border:1px solid #f3d98b;border-radius:4px;';
    table.parentNode.insertBefore(note, table);

    rows.forEach(function (row) {
      var cell = row.cells[1] || row.cells[0];
      var handle = document.createElement('span');
      handle.className = 'reorder-handle';
      handle.textContent = '\u2630';
      handle.title = 'Drag to reorder';
      handle.draggable = true;
      handle.style.cssText = 'cursor:grab;margin-right:10px;color:#666;user-select:none;';
      cell.insertBefore(handle, cell.firstChild);

      handle.addEventListener('dragstart', function (e) {
        dragged = row;
        row.style.opacity = '0.45';
        e.dataTransfer.effectAllowed = 'move';
        e.dataTransfer.setData('text/plain', 'row');
        try { e.dataTransfer.setDragImage(row, 10, 10); } catch (err) { /* old browser */ }
      });
      handle.addEventListener('dragend', function () {
        row.style.opacity = '';
        dragged = null;
        renumber();
      });
      row.addEventListener('dragover', function (e) {
        if (!dragged || dragged === row) { return; }
        e.preventDefault();
        var box = row.getBoundingClientRect();
        var below = (e.clientY - box.top) > box.height / 2;
        tbody.insertBefore(dragged, below ? row.nextSibling : row);
      });
      row.addEventListener('drop', function (e) { e.preventDefault(); });
    });
  });
})();
