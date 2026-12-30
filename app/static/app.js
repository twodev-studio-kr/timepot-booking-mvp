// Slot picker for the item detail page.
document.addEventListener("DOMContentLoaded", function () {
  var form = document.getElementById("book-form");
  if (!form) return;
  var slotInput = document.getElementById("slot-id");
  var submit = document.getElementById("book-submit");

  // Day tabs: show the matching slot group.
  document.querySelectorAll(".day-tab").forEach(function (tab) {
    tab.addEventListener("click", function () {
      var day = tab.dataset.day;
      document.querySelectorAll(".day-tab").forEach(function (t) { t.classList.remove("active"); });
      tab.classList.add("active");
      document.querySelectorAll(".slot-group").forEach(function (g) {
        g.style.display = g.dataset.day === day ? "grid" : "none";
      });
      clearSelection();
    });
  });

  function clearSelection() {
    document.querySelectorAll(".slot.selected").forEach(function (s) { s.classList.remove("selected"); });
    slotInput.value = "";
    submit.disabled = true;
    submit.textContent = "시간대를 선택하세요";
  }

  document.querySelectorAll(".slot:not(.full)").forEach(function (slot) {
    slot.addEventListener("click", function () {
      document.querySelectorAll(".slot.selected").forEach(function (s) { s.classList.remove("selected"); });
      slot.classList.add("selected");
      slotInput.value = slot.dataset.slot;
      submit.disabled = false;
      submit.textContent = slot.dataset.time + " 예약하기";
    });
  });
});
