const DAY_LABELS = {
  mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday",
  fri: "Friday", sat: "Saturday", sun: "Sunday",
};

const DAY_SHORT = {
  mon: "Mon", tue: "Tue", wed: "Wed", thu: "Thu",
  fri: "Fri", sat: "Sat", sun: "Sun",
};

const TYPE_LABELS = {
  breakfast: "Breakfast", lunch: "Lunch", dinner: "Dinner", snack: "Snack",
};

const PLACEHOLDER_IMAGE = "https://images.unsplash.com/photo-1495195134817-aeb325a55b65?w=600&h=400&fit=crop";

function defaultMealType() {
  const hour = new Date().getHours();
  if (hour < 11) return "breakfast";
  if (hour < 15) return "lunch";
  if (hour < 21) return "dinner";
  return "snack";
}

// --- Week navigation ---

function getMonday(d) {
  const date = new Date(d);
  const day = date.getDay();
  const diff = date.getDate() - day + (day === 0 ? -6 : 1);
  date.setDate(diff);
  return date;
}

function formatWeekStart(d) {
  const yyyy = d.getFullYear();
  const mm = String(d.getMonth() + 1).padStart(2, "0");
  const dd = String(d.getDate()).padStart(2, "0");
  return `${yyyy}-${mm}-${dd}`;
}

function formatWeekLabel(mondayStr) {
  // Defensive: re-derive Monday to guard against off-by-one from timezone drift
  const parsed = new Date(mondayStr + "T00:00:00");
  const mon = getMonday(parsed);
  const sun = new Date(mon);
  sun.setDate(mon.getDate() + 6);
  const sameYear = mon.getFullYear() === sun.getFullYear();
  const monOpts = sameYear
    ? { month: "short", day: "numeric" }
    : { month: "short", day: "numeric", year: "numeric" };
  const sunOpts = { month: "short", day: "numeric", year: "numeric" };
  return `${mon.toLocaleDateString(undefined, monOpts)} — ${sun.toLocaleDateString(undefined, sunOpts)}`;
}

function assertMondayWeekStart(weekStr) {
  const d = new Date(weekStr + "T00:00:00");
  if (d.getDay() !== 1) {
    const corrected = formatWeekStart(getMonday(d));
    console.error(`week_start "${weekStr}" is not a Monday — corrected to "${corrected}"`);
    showToast("Internal error: invalid week start date — auto-corrected.", { error: true });
    return corrected;
  }
  return weekStr;
}

let _currentWeek = formatWeekStart(getMonday(new Date()));

function navigateWeek(offset) {
  const d = new Date(_currentWeek + "T00:00:00");
  d.setDate(d.getDate() + offset * 7);
  _currentWeek = assertMondayWeekStart(formatWeekStart(d));
  updateWeekDisplay();
  fetchMeals();
}

function updateWeekDisplay() {
  const label = document.getElementById("week-label");
  if (label) label.textContent = formatWeekLabel(_currentWeek);

  const todayWeek = formatWeekStart(getMonday(new Date()));
  const todayBtn = document.getElementById("btn-today");
  if (todayBtn) todayBtn.style.display = _currentWeek === todayWeek ? "none" : "";
}

function goToToday() {
  _currentWeek = assertMondayWeekStart(formatWeekStart(getMonday(new Date())));
  updateWeekDisplay();
  fetchMeals();
}

// --- Repeat last week ---

async function repeatLastWeek() {
  const targetWeek = _currentWeek;
  const d = new Date(targetWeek + "T00:00:00");
  d.setDate(d.getDate() - 7);
  const sourceWeek = formatWeekStart(d);

  // Check if current week already has meals
  try {
    const checkRes = await fetch(`/api/meals?week=${targetWeek}`);
    if (checkRes.ok) {
      const existing = await checkRes.json();
      if (existing.length > 0) {
        if (!await confirmDialog("This week already has meals. Copy last week's meals anyway? (Duplicates will be skipped.)", { okLabel: "Copy" })) return;
      }
    }
  } catch {
    // Proceed anyway
  }

  try {
    const res = await fetch(`/api/meals/copy-week?source_week=${sourceWeek}&target_week=${targetWeek}`, {
      method: "POST",
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast("Failed to copy meals: " + (formatDetail(err.detail) || res.statusText), { error: true });
      return;
    }
    const copied = await res.json();
    await fetchMeals();
    if (copied.length === 0) {
      showToast("No meals to copy from last week.");
    } else {
      showToast(`Copied ${copied.length} meal${copied.length === 1 ? "" : "s"} from last week!`);
    }
  } catch {
    showToast("Failed to copy meals. Please try again.", { error: true });
  }
}

// --- Modal ---

let _modalCloseTimer = null;

async function fetchMealTemplates() {
  try {
    const res = await fetch("/api/meals/templates");
    if (!res.ok) return;
    _mealTemplates = await res.json();
    const datalist = document.getElementById("meal-name-suggestions");
    if (datalist) {
      datalist.innerHTML = _mealTemplates.map(
        (t) => `<option value="${escHtml(t.name)}">`
      ).join("");
    }
  } catch { /* ignore */ }
}

function openModal(title, { autoFocus = true } = {}) {
  // Cancel any pending close timeout to prevent it from hiding this modal
  if (_modalCloseTimer) {
    clearTimeout(_modalCloseTimer);
    _modalCloseTimer = null;
  }
  const overlay = document.getElementById("meal-modal");
  const titleEl = document.getElementById("modal-title");
  if (titleEl) titleEl.textContent = title || "Add a Meal";
  overlay.style.display = "flex";
  // Trigger reflow for transition
  void overlay.offsetWidth;
  overlay.classList.add("modal-visible");
  if (autoFocus) document.getElementById("meal-name").focus();
  fetchMealTemplates();
}

function closeModal() {
  const overlay = document.getElementById("meal-modal");
  overlay.classList.remove("modal-visible");
  if (_modalCloseTimer) clearTimeout(_modalCloseTimer);
  _modalCloseTimer = setTimeout(() => {
    overlay.style.display = "none";
    _modalCloseTimer = null;
  }, 200);
  cancelEdit();
}

// --- API helpers ---

async function fetchMeals() {
  try {
    const res = await fetch(`/api/meals?week=${_currentWeek}`);
    if (!res.ok) {
      if (res.status >= 500) {
        showToast("Could not load meals. The server may be experiencing issues.", { error: true });
      } else {
        showToast("Could not load meals. Please try refreshing.", { error: true });
      }
      return;
    }
    const meals = await res.json();
    renderMeals(meals);
    updateDayDropdownCounts(meals);
    updateRepeatButton();
  } catch {
    showToast("Could not load meals. Check your connection and try again.", { error: true });
  }
}

async function updateRepeatButton() {
  const btn = document.getElementById("btn-repeat-week");
  if (!btn) return;
  const d = new Date(_currentWeek + "T00:00:00");
  d.setDate(d.getDate() - 7);
  const prevWeek = formatWeekStart(d);
  try {
    const res = await fetch(`/api/meals?week=${prevWeek}`);
    if (res.ok) {
      const meals = await res.json();
      btn.disabled = meals.length === 0;
      btn.title = meals.length === 0
        ? "Copies last week\u2019s meals into the current week. Available when the previous week has meals."
        : "Copy last week\u2019s meals into the current week";
    }
  } catch { /* leave button enabled on error */ }
}

let _editingMealId = null;
let _mealsCache = [];
let _mealTemplates = [];

function showFieldError(input, message) {
  clearFieldError(input);
  input.classList.add("field-error");
  const hint = document.createElement("span");
  hint.className = "field-error-hint";
  hint.textContent = message;
  input.parentNode.appendChild(hint);
  input.focus();
  input.select();
}

function clearFieldError(input) {
  input.classList.remove("field-error");
  const existing = input.parentNode.querySelector(".field-error-hint");
  if (existing) existing.remove();
}

async function addMeal(event) {
  event.preventDefault();
  const form = event.target;
  clearFieldError(form.name);
  const imageUrlField = document.getElementById("meal-image-url");
  const data = {
    name: form.name.value.trim(),
    day: form.day.value,
    meal_type: form.meal_type.value,
    ingredients: form.ingredients.value.trim(),
    week_start: _currentWeek,
    image_url: imageUrlField ? imageUrlField.value.trim() : "",
  };

  // Snapshot pre-edit state for undo
  const preEditSnapshot = _editingMealId
    ? _mealsCache.find((m) => m.id === _editingMealId)
    : null;

  try {
    let res;
    if (_editingMealId) {
      res = await fetch(`/api/meals/${_editingMealId}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (res.status === 409) {
        const err = await res.json().catch(() => ({}));
        const detail = formatDetail(err.detail) || "Conflict";
        showToast("Failed to update meal: " + detail, { error: true });
        if (detail.includes("already exists")) {
          showFieldError(form.name, "Try a different name, day, or meal type.");
        }
        return;
      }
    } else {
      res = await fetch("/api/meals", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(data),
      });
      if (res.status === 409) {
        const err = await res.json().catch(() => ({}));
        const detail = formatDetail(err.detail) || "";
        if (detail.includes("Submit again to confirm")) {
          // Find available meal types for this day (#309)
          const takenTypes = new Set(
            _mealsCache.filter((m) => m.day === data.day).map((m) => m.meal_type)
          );
          const allTypes = ["breakfast", "lunch", "dinner", "snack"];
          const available = allTypes.filter((t) => t !== data.meal_type && !takenTypes.has(t));
          const extras = available.map((t) => ({
            label: `Change to ${TYPE_LABELS[t]}`,
            value: t,
          }));

          const result = await confirmDialog(
            "A meal already exists for this day and meal type. Add anyway?",
            { okLabel: "Add anyway", extras }
          );
          if (result === false) return;
          if (result !== true) {
            // User picked an alternative meal type
            data.meal_type = result;
            form.meal_type.value = result;
          }
          res = await fetch("/api/meals?force=true", {
            method: "POST",
            headers: { "Content-Type": "application/json" },
            body: JSON.stringify(data),
          });
        } else {
          showToast("Failed to add meal: " + detail, { error: true });
          if (detail.includes("already exists")) {
            showFieldError(form.name, "Try a different name, day, or meal type.");
          }
          return;
        }
      }
    }
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      const action = _editingMealId ? "update" : "add";
      showToast(`Failed to ${action} meal: ` + (formatDetail(err.detail) || res.statusText), { error: true });
      return;
    }
    const saved = await res.json();
    const wasEditing = _editingMealId;
    const keepAdding = !wasEditing && document.getElementById("keep-adding").checked;
    const prevDay = form.day.value;
    const prevMealType = form.meal_type.value;
    // Remember last-used day so the FAB can restore it next time
    if (prevDay) localStorage.setItem("mise_last_day", prevDay);
    cancelEdit();
    if (!wasEditing) {
      if (keepAdding) {
        // Temporarily restore day; will auto-advance after fetchMeals (#177)
        form.day.value = prevDay;
        form.meal_type.value = prevMealType;
        form.name.focus();
      } else {
        closeModal();
      }
    } else {
      closeModal();
    }
    await fetchMeals();
    // Auto-advance to next empty day when Keep Adding is active (#177)
    if (keepAdding) {
      const filledDays = new Set(_mealsCache.map((m) => m.day));
      const nextEmpty = DAY_ORDER.find((d) => !filledDays.has(d));
      if (nextEmpty) {
        form.day.value = nextEmpty;
      }
      // If all days have meals, stay on prevDay (already set above)
    }
    const card = document.querySelector(`.meal-card[data-meal-id="${saved.id}"]`);
    if (card) {
      card.scrollIntoView({ behavior: "smooth", block: "center" });
      card.classList.add("card-highlight");
      card.addEventListener("animationend", () => card.classList.remove("card-highlight"), { once: true });
    }
    if (wasEditing) {
      if (preEditSnapshot) {
        const revertId = saved.id;
        showToast("Meal updated!", {
          action: {
            label: "Undo",
            onClick: async () => {
              try {
                const r = await fetch(`/api/meals/${revertId}`, {
                  method: "PUT",
                  headers: { "Content-Type": "application/json" },
                  body: JSON.stringify({
                    name: preEditSnapshot.name,
                    day: preEditSnapshot.day,
                    meal_type: preEditSnapshot.meal_type,
                    ingredients: preEditSnapshot.ingredients || "",
                    week_start: preEditSnapshot.week_start || _currentWeek,
                    image_url: preEditSnapshot.image_url || "",
                  }),
                });
                if (r.ok) {
                  await fetchMeals();
                  showToast("Edit reverted.");
                } else {
                  showToast("Could not undo.", { error: true });
                }
              } catch {
                showToast("Could not undo.", { error: true });
              }
            },
          },
        });
      } else {
        showToast("Meal updated!");
      }
    } else {
      const undoId = saved.id;
      showToast("Meal added!", {
        action: {
          label: "Undo",
          onClick: async () => {
            try {
              const r = await fetch(`/api/meals/${undoId}`, { method: "DELETE" });
              if (r.ok) {
                await fetchMeals();
                showToast("Meal removed.");
              } else {
                showToast("Could not undo.", { error: true });
              }
            } catch {
              showToast("Could not undo.", { error: true });
            }
          },
        },
      });
    }
  } catch {
    const action = _editingMealId ? "update" : "add";
    showToast(`Could not ${action} meal. Check your connection and try again.`, { error: true });
  }
}

function startEdit(meal) {
  _editingMealId = meal.id;
  const form = document.getElementById("meal-form");
  form.name.value = meal.name;
  form.day.value = meal.day;
  form.meal_type.value = meal.meal_type;
  form.ingredients.value = meal.ingredients || "";
  const imageUrlField = document.getElementById("meal-image-url");
  if (imageUrlField) imageUrlField.value = meal.image_url || "";
  const submitBtn = form.querySelector("button[type='submit']");
  submitBtn.textContent = "Save Changes";
  const cancelBtn = document.getElementById("btn-cancel-edit");
  if (cancelBtn) cancelBtn.style.display = "";
  const keepWrapper = document.getElementById("keep-adding-wrapper");
  if (keepWrapper) keepWrapper.style.display = "none";
  openModal("Edit Meal", { autoFocus: false });
}

function cancelEdit() {
  _editingMealId = null;
  const form = document.getElementById("meal-form");
  // Save keep-adding state BEFORE form.reset(), because reset fires a change
  // event on the checkbox which overwrites localStorage to "0" (#207)
  const keepState = localStorage.getItem("mise_keep_adding");
  form.reset();
  const submitBtn = form.querySelector("button[type='submit']");
  submitBtn.textContent = "Add Meal";
  const cancelBtn = document.getElementById("btn-cancel-edit");
  if (cancelBtn) cancelBtn.style.display = "none";
  const keepWrapper = document.getElementById("keep-adding-wrapper");
  if (keepWrapper) keepWrapper.style.display = "";
  // Restore keep-adding checkbox from the pre-reset state
  const keepCb = document.getElementById("keep-adding");
  if (keepCb) {
    keepCb.checked = keepState === "1";
    localStorage.setItem("mise_keep_adding", keepState || "0");
  }
}

async function deleteMeal(id) {
  if (!await confirmDialog("Delete this meal?", { okLabel: "Delete" })) return;
  // Snapshot meal data before deleting so we can undo
  const snapshot = _mealsCache.find((m) => m.id === id);
  const res = await fetch(`/api/meals/${id}`, { method: "DELETE" });
  if (!res.ok) {
    showToast("Failed to delete meal.", { error: true });
    return;
  }
  await fetchMeals();
  if (snapshot) {
    showToast("Meal deleted!", {
      duration: 8000,
      action: {
        label: "Undo",
        onClick: async () => {
          try {
            const r = await fetch("/api/meals?force=true", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                name: snapshot.name,
                day: snapshot.day,
                meal_type: snapshot.meal_type,
                ingredients: snapshot.ingredients || "",
                week_start: snapshot.week_start || _currentWeek,
                image_url: snapshot.image_url || "",
              }),
            });
            if (r.ok) {
              await fetchMeals();
              showToast("Meal restored.");
            } else {
              showToast("Could not undo.", { error: true });
            }
          } catch {
            showToast("Could not undo.", { error: true });
          }
        },
      },
    });
  } else {
    showToast("Meal deleted!");
  }
}

function copyMeal(id) {
  const meal = _mealsCache.find((m) => m.id === id);
  if (!meal) return;
  cancelEdit();
  const form = document.getElementById("meal-form");
  form.name.value = meal.name;
  form.day.value = "";
  form.meal_type.value = meal.meal_type;
  form.ingredients.value = meal.ingredients || "";
  const imageUrlField = document.getElementById("meal-image-url");
  if (imageUrlField) imageUrlField.value = meal.image_url || "";
  openModal("Copy Meal to...");
}

async function clearDay(day) {
  const label = DAY_LABELS[day] || day;
  if (!await confirmDialog(`Clear all meals for ${label}?`, { okLabel: "Clear" })) return;
  try {
    const res = await fetch(`/api/meals/day/${day}?week=${_currentWeek}`, { method: "DELETE" });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast("Failed to clear day: " + (formatDetail(err.detail) || res.statusText), { error: true });
      return;
    }
    const data = await res.json();
    await fetchMeals();
    showToast(`Cleared ${data.deleted} meal${data.deleted === 1 ? "" : "s"} from ${label}`);
  } catch {
    showToast("Could not clear day. Check your connection and try again.", { error: true });
  }
}

async function fetchShopping() {
  const weekLabel = document.getElementById("shopping-week-label");
  if (weekLabel) weekLabel.textContent = formatWeekLabel(_currentWeek);
  try {
    const res = await fetch(`/api/shopping?week=${_currentWeek}`);
    if (!res.ok) {
      if (res.status >= 500) {
        showToast("Could not load shopping list. The server may be experiencing issues.", { error: true });
      } else {
        showToast("Could not load shopping list. Please try refreshing.", { error: true });
      }
      return;
    }
    const data = await res.json();
    renderShopping(data.items);
    renderExtras(data.extras || []);
  } catch {
    showToast("Could not load shopping list. Check your connection and try again.", { error: true });
  }
}

async function addExtra(event) {
  event.preventDefault();
  const form = event.target;
  const name = form.name.value.trim();
  if (!name) return;
  try {
    const res = await fetch("/api/shopping/extras", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name }),
    });
    if (!res.ok) {
      showToast("Failed to add item.", { error: true });
      return;
    }
    form.reset();
    await fetchShopping();
  } catch {
    showToast("Could not add item. Check your connection and try again.", { error: true });
  }
}

async function deleteExtra(id) {
  const res = await fetch(`/api/shopping/extras/${id}`, { method: "DELETE" });
  if (!res.ok) {
    showToast("Failed to delete item.", { error: true });
    return;
  }
  await fetchShopping();
}

// --- Drag-and-drop ---

let _dragMealId = null;

function onDragStart(e) {
  const card = e.target.closest(".meal-card");
  if (!card) return;
  _dragMealId = Number(card.dataset.mealId);
  card.classList.add("dragging");
  e.dataTransfer.effectAllowed = "move";
  e.dataTransfer.setData("text/plain", String(_dragMealId));
}

function onDragEnd(e) {
  const card = e.target.closest(".meal-card");
  if (card) card.classList.remove("dragging");
  _dragMealId = null;
  document.querySelectorAll(".day-group.drop-target").forEach((el) => el.classList.remove("drop-target"));
}

function onDragOver(e) {
  if (_dragMealId === null) return;
  const dayGroup = e.target.closest(".day-group");
  if (!dayGroup) return;
  e.preventDefault();
  e.dataTransfer.dropEffect = "move";
  // Highlight only the current drop target
  document.querySelectorAll(".day-group.drop-target").forEach((el) => {
    if (el !== dayGroup) el.classList.remove("drop-target");
  });
  dayGroup.classList.add("drop-target");
}

function onDragLeave(e) {
  const dayGroup = e.target.closest(".day-group");
  if (dayGroup && !dayGroup.contains(e.relatedTarget)) {
    dayGroup.classList.remove("drop-target");
  }
}

async function moveMeal(mealId, targetDay) {
  const meal = _mealsCache.find((m) => m.id === mealId);
  if (!meal || meal.day === targetDay) return;

  try {
    const res = await fetch(`/api/meals/${meal.id}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        name: meal.name,
        day: targetDay,
        meal_type: meal.meal_type,
        ingredients: meal.ingredients || "",
        week_start: meal.week_start || _currentWeek,
        image_url: meal.image_url || "",
      }),
    });
    if (!res.ok) {
      const err = await res.json().catch(() => ({}));
      showToast("Failed to move meal: " + (formatDetail(err.detail) || res.statusText), { error: true });
      return;
    }
    await fetchMeals();
    showToast(`Moved "${meal.name}" to ${DAY_LABELS[targetDay]}`);
  } catch {
    showToast("Could not move meal. Check your connection and try again.", { error: true });
  }
}

async function onDrop(e) {
  e.preventDefault();
  const dayGroup = e.target.closest(".day-group");
  if (!dayGroup || _dragMealId === null) return;
  dayGroup.classList.remove("drop-target");

  // Find the target day from the day-group's first badge
  const badge = dayGroup.querySelector(".day-badge");
  if (!badge) return;
  const targetDay = DAY_ORDER.find((d) => badge.classList.contains(`day-badge-${d}`));
  if (!targetDay) return;

  await moveMeal(_dragMealId, targetDay);
}

// --- Touch drag-and-drop ---

let _touchDragEl = null;
let _touchClone = null;
let _touchStartY = 0;
let _touchStartX = 0;
let _touchMoved = false;

function onTouchStart(e) {
  const card = e.target.closest(".meal-card");
  if (!card) return;
  // Don't interfere with button taps
  if (e.target.closest("button")) return;
  _touchDragEl = card;
  _touchMoved = false;
  const touch = e.touches[0];
  _touchStartX = touch.clientX;
  _touchStartY = touch.clientY;
}

function onTouchMove(e) {
  if (!_touchDragEl) return;
  const touch = e.touches[0];
  const dx = touch.clientX - _touchStartX;
  const dy = touch.clientY - _touchStartY;

  // Only start drag after moving 10px (avoids accidental drags)
  if (!_touchMoved && Math.abs(dx) < 10 && Math.abs(dy) < 10) return;

  if (!_touchMoved) {
    _touchMoved = true;
    _dragMealId = Number(_touchDragEl.dataset.mealId);
    _touchDragEl.classList.add("dragging");
    // Create a floating clone
    _touchClone = _touchDragEl.cloneNode(true);
    _touchClone.classList.add("touch-drag-clone");
    _touchClone.style.width = _touchDragEl.offsetWidth + "px";
    document.body.appendChild(_touchClone);
  }

  e.preventDefault();
  _touchClone.style.left = touch.clientX - _touchClone.offsetWidth / 2 + "px";
  _touchClone.style.top = touch.clientY - 20 + "px";

  // Highlight drop target
  const target = document.elementFromPoint(touch.clientX, touch.clientY);
  const dayGroup = target && target.closest(".day-group");
  document.querySelectorAll(".day-group.drop-target").forEach((el) => {
    if (el !== dayGroup) el.classList.remove("drop-target");
  });
  if (dayGroup) dayGroup.classList.add("drop-target");
}

function onTouchEnd(e) {
  if (!_touchDragEl) return;

  if (_touchMoved && _touchClone) {
    // Find drop target
    const touch = e.changedTouches[0];
    const target = document.elementFromPoint(touch.clientX, touch.clientY);
    const dayGroup = target && target.closest(".day-group");

    if (dayGroup && _dragMealId !== null) {
      const badge = dayGroup.querySelector(".day-badge");
      const targetDay = badge && DAY_ORDER.find((d) => badge.classList.contains(`day-badge-${d}`));
      if (targetDay) {
        moveMeal(_dragMealId, targetDay);
      }
    }

    _touchClone.remove();
    _touchClone = null;
    document.querySelectorAll(".day-group.drop-target").forEach((el) => el.classList.remove("drop-target"));
  }

  _touchDragEl.classList.remove("dragging");
  _touchDragEl = null;
  _dragMealId = null;
  _touchMoved = false;
}

// --- Renderers ---

const DAY_ORDER = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"];

function prefillAddMealDay(day) {
  cancelEdit(); // Reset form to clean state (prevents stale Keep Adding state from overriding)
  const form = document.getElementById("meal-form");
  if (form) form.day.value = day;
  openModal("Add a Meal");
}


function updateDayDropdownCounts(meals) {
  const select = document.getElementById("meal-day");
  if (!select) return;
  const counts = {};
  for (const m of meals) {
    counts[m.day] = (counts[m.day] || 0) + 1;
  }
  for (const opt of select.options) {
    if (!opt.value) continue; // skip "— select —"
    const label = DAY_LABELS[opt.value] || opt.value;
    const count = counts[opt.value] || 0;
    opt.textContent = count > 0 ? `${label} (${count} meal${count > 1 ? "s" : ""})` : label;
  }
}

function renderMeals(meals) {
  const container = document.getElementById("meals-container");

  // Store meal data for edit lookups
  _mealsCache = meals;

  // Group meals by day
  const byDay = {};
  for (const m of meals) {
    if (!byDay[m.day]) byDay[m.day] = [];
    byDay[m.day].push(m);
  }

  // Meal-type distribution summary
  const typeCounts = { breakfast: 0, lunch: 0, dinner: 0, snack: 0 };
  for (const m of meals) {
    if (typeCounts[m.meal_type] !== undefined) typeCounts[m.meal_type]++;
  }
  const totalMeals = meals.length;

  let html = "";
  if (totalMeals === 0 && !localStorage.getItem("mise_onboarded")) {
    html += `<div class="onboarding-hint">
      <p>Welcome to Mise! Get started by tapping the <strong>+</strong> button below to add your first meal.</p>
    </div>`;
  }
  html += `<div class="meal-summary">${totalMeals} meal${totalMeals === 1 ? "" : "s"} planned this week</div>`;
  if (totalMeals > 0) {
    localStorage.setItem("mise_onboarded", "1");
    html += `<div class="meal-distribution">`;
    for (const [type, count] of Object.entries(typeCounts)) {
      const label = TYPE_LABELS[type] || type;
      html += `<span class="distribution-chip${count === 0 ? " distribution-gap" : ""}">${label}: ${count}</span>`;
    }
    // Highlight gaps: days with no meals
    const emptyDays = DAY_ORDER.filter((d) => !byDay[d]);
    if (emptyDays.length > 0 && emptyDays.length < 7) {
      const dayNames = emptyDays.map((d) => DAY_SHORT[d]).join(", ");
      html += `<span class="distribution-chip distribution-gap">No meals: ${dayNames}</span>`;
    }
    html += `</div>`;
  }

  for (const day of DAY_ORDER) {
    const dayMeals = byDay[day];
    html += `<div class="day-group">`;
    html += `<div class="day-header">`;
    html += `<span class="day-label"><span class="day-badge day-badge-${day}">${escHtml(DAY_SHORT[day] ?? day)}</span> ${escHtml(DAY_LABELS[day] ?? day)}</span>`;
    html += `<div class="day-header-actions">`;
    html += `<button class="btn-add-day" data-day="${day}">+ Add</button>`;
    if (dayMeals) {
      html += `<button class="btn-clear-day" data-day="${day}">Clear day</button>`;
    }
    html += `</div>`;
    html += `</div>`;

    if (dayMeals) {
      html += `<div class="meal-card-grid">`;
      html += dayMeals.map((m) => {
        const imgUrl = m.image_url || PLACEHOLDER_IMAGE;
        const typeClass = `meal-type-${m.meal_type || "dinner"}`;
        return `
        <div class="meal-card has-image" data-meal-id="${m.id}" draggable="true">
          <div class="meal-card-image" style="background-image: url('${escHtml(imgUrl)}')"></div>
          <div class="meal-card-body">
            <div class="meal-card-name">${escHtml(m.name)}</div>
            <div class="meal-card-meta">
              <span class="meal-card-type ${typeClass}">${escHtml(TYPE_LABELS[m.meal_type] ?? m.meal_type)}</span>
              ${m.ingredients ? `<span class="meal-card-ingredients">${escHtml(m.ingredients)}</span>` : `<span class="meal-card-ingredients meal-card-no-ingredients">No ingredients</span>`}
            </div>
          </div>
          <div class="meal-card-actions">
            <button class="btn-copy-meal" data-id="${m.id}">Copy</button>
            <button class="btn-edit" data-id="${m.id}">Edit</button>
            <button class="btn-delete" data-id="${m.id}">Delete</button>
          </div>
        </div>`;
      }).join("");
      html += `</div>`;
    } else {
      html += `<p class="empty-day-msg">No meals planned</p>`;
    }
    html += `</div>`;
  }

  container.innerHTML = html;
}

const CHECKED_KEY = "mise_checked_items";

function getChecked() {
  try {
    return new Set(JSON.parse(localStorage.getItem(CHECKED_KEY) || "[]"));
  } catch {
    return new Set();
  }
}

function setChecked(checked) {
  localStorage.setItem(CHECKED_KEY, JSON.stringify([...checked]));
}

function toggleChecked(name) {
  const checked = getChecked();
  if (checked.has(name)) {
    checked.delete(name);
  } else {
    checked.add(name);
  }
  setChecked(checked);
  const id = `item-${encodeURIComponent(name)}`;
  const li = document.getElementById(id);
  if (li) li.classList.toggle("checked", checked.has(name));
  updateShoppingCount();
}

function clearChecked() {
  setChecked(new Set());
  document.querySelectorAll("#shopping-list li.checked").forEach((li) => {
    li.classList.remove("checked");
    const cb = li.querySelector('input[type="checkbox"]');
    if (cb) cb.checked = false;
  });
  updateShoppingCount();
}

function updateShoppingCount() {
  const el = document.getElementById("shopping-count");
  if (!el) return;
  const items = document.querySelectorAll("#shopping-list li:not(.category-header):not(.empty-state)");
  const total = items.length;
  if (total === 0) {
    el.style.display = "none";
    return;
  }
  const checkedCount = document.querySelectorAll("#shopping-list li.checked").length;
  el.textContent = `${checkedCount}/${total} items checked`;
  el.style.display = "";
}

function renderShopping(items) {
  const list = document.getElementById("shopping-list");
  if (!items.length) {
    list.innerHTML = '<li class="empty-state">No items yet. Plan some meals first!</li>';
    updateShoppingCount();
    return;
  }
  const checked = getChecked();
  const groups = {};
  items.forEach((item) => {
    const cat = item.category || "Other";
    if (!groups[cat]) groups[cat] = [];
    groups[cat].push(item);
  });
  const categoryOrder = ["Produce", "Dairy", "Protein", "Bakery", "Pantry", "Frozen", "Beverages", "Other"];
  const sortedCategories = Object.keys(groups).sort((a, b) => {
    const ai = categoryOrder.indexOf(a);
    const bi = categoryOrder.indexOf(b);
    return (ai === -1 ? 999 : ai) - (bi === -1 ? 999 : bi);
  });
  list.innerHTML = sortedCategories.map((cat) => {
    const header = `<li class="category-header">${escHtml(cat)}</li>`;
    const rows = groups[cat].map((item) => {
      const isChecked = checked.has(item.name);
      const id = `item-${encodeURIComponent(item.name)}`;
      const qtyHtml = item.quantity ? ` <span class="item-qty">${escHtml(item.quantity)}</span>` : "";
      const mealsHtml = item.meals && item.meals.length
        ? ` <span class="item-meals">${item.meals.map(escHtml).join(", ")}</span>`
        : "";
      return `<li id="${id}" class="${isChecked ? "checked" : ""}">
        <input type="checkbox" aria-label="Mark ${escHtml(item.name)} as bought"
          ${isChecked ? "checked" : ""} data-item-name="${escHtml(item.name)}">
        <span>${escHtml(item.name)}${qtyHtml}${mealsHtml}</span>
      </li>`;
    }).join("");
    return header + rows;
  }).join("");
  updateShoppingCount();
}

function renderExtras(extras) {
  const list = document.getElementById("extras-list");
  if (!extras.length) {
    list.innerHTML = '<li class="empty-state">No extra items added.</li>';
    return;
  }
  list.innerHTML = extras.map((item) => `<li>
    <span>${escHtml(item.name)}</span>
    <button class="btn-delete-extra" data-id="${item.id}">Remove</button>
  </li>`).join("");
}

// --- Tab switching ---

function switchTab(target) {
  const buttons = document.querySelectorAll(".tab-btn");
  const panels = document.querySelectorAll(".tab-panel");

  buttons.forEach((b) => b.classList.remove("active"));
  panels.forEach((p) => p.classList.remove("active"));

  const btn = document.querySelector(`.tab-btn[data-tab="${target}"]`);
  if (btn) btn.classList.add("active");
  const panel = document.getElementById(`tab-${target}`);
  if (panel) panel.classList.add("active");

  if (target === "shopping") fetchShopping();
}

function getTabFromHash() {
  const hash = window.location.hash.replace("#", "");
  if (hash === "shopping") return "shopping";
  return "meal-plan";
}

function initTabs() {
  const buttons = document.querySelectorAll(".tab-btn");

  buttons.forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tab;
      window.location.hash = target === "meal-plan" ? "#plan" : "#shopping";
    });
  });

  window.addEventListener("hashchange", () => {
    switchTab(getTabFromHash());
  });
}

// --- Clipboard export ---

async function copyShoppingList() {
  const items = document.querySelectorAll("#shopping-list li:not(.empty-state)");
  if (!items.length) {
    showToast("Nothing to copy!");
    return;
  }
  const lines = Array.from(items).map((li) => {
    const span = li.querySelector("span");
    return span ? span.textContent.trim() : li.textContent.trim();
  });
  const text = lines.join("\n");
  try {
    await navigator.clipboard.writeText(text);
    showToast("Copied to clipboard!");
  } catch {
    showToast("Copy failed — try selecting manually.");
  }
}

// --- Bulk meal import ---

const VALID_DAYS = new Set(Object.keys(DAY_LABELS));
const VALID_TYPES = new Set(Object.keys(TYPE_LABELS));

function parseBulkLine(line, lineNum) {
  const parts = line.split(",").map((s) => s.trim());
  if (parts.length < 3) {
    return { error: `Line ${lineNum}: need at least Day, Type, Name (got ${parts.length} fields)` };
  }
  const day = parts[0].toLowerCase().slice(0, 3);
  const mealType = parts[1].toLowerCase();
  const name = parts[2];
  const ingredients = parts.slice(3).join(", ");
  if (!VALID_DAYS.has(day)) {
    return { error: `Line ${lineNum}: invalid day "${parts[0]}" — use Mon, Tue, Wed, Thu, Fri, Sat, or Sun` };
  }
  if (!VALID_TYPES.has(mealType)) {
    return { error: `Line ${lineNum}: invalid type "${parts[1]}" — use Breakfast, Lunch, Dinner, or Snack` };
  }
  if (!name) {
    return { error: `Line ${lineNum}: meal name is empty` };
  }
  return { meal: { name, day, meal_type: mealType, ingredients, week_start: _currentWeek } };
}

async function bulkAddMeals() {
  const textarea = document.getElementById("bulk-input");
  const errorsDiv = document.getElementById("bulk-errors");
  const lines = textarea.value.split("\n").filter((l) => l.trim());

  if (!lines.length) {
    showToast("Nothing to import — paste some meals first.", { error: true });
    return;
  }

  // Parse all lines first
  const parsed = lines.map((line, i) => parseBulkLine(line, i + 1));
  const parseErrors = parsed.filter((p) => p.error).map((p) => p.error);
  if (parseErrors.length) {
    errorsDiv.innerHTML = parseErrors.map(escHtml).join("<br>");
    errorsDiv.style.display = "";
    return;
  }

  // Submit each meal
  const errors = [];
  let added = 0;
  for (let i = 0; i < parsed.length; i++) {
    const { meal } = parsed[i];
    try {
      const res = await fetch("/api/meals?force=true", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(meal),
      });
      if (!res.ok) {
        const err = await res.json().catch(() => ({}));
        errors.push(`Line ${i + 1} ("${meal.name}"): ${formatDetail(err.detail) || res.statusText}`);
      } else {
        added++;
      }
    } catch {
      errors.push(`Line ${i + 1} ("${meal.name}"): network error`);
    }
  }

  if (errors.length) {
    errorsDiv.innerHTML = errors.map(escHtml).join("<br>");
    errorsDiv.style.display = "";
  } else {
    errorsDiv.style.display = "none";
    textarea.value = "";
    document.getElementById("bulk-meal-details").open = false;
  }

  if (added > 0) {
    await fetchMeals();
    showToast(`Imported ${added} meal${added === 1 ? "" : "s"}${errors.length ? ` (${errors.length} failed)` : ""}`);
  } else if (errors.length) {
    showToast("Import failed — check errors above.", { error: true });
  }
}

// --- Toast ---

let _toastTimer = null;
function dismissToast() {
  const el = document.getElementById("toast");
  clearTimeout(_toastTimer);
  el.classList.remove("toast-visible");
  el.classList.remove("toast-error");
}
function showToast(msg, { error = false, action = null, duration = null } = {}) {
  const el = document.getElementById("toast");
  if (error) {
    el.innerHTML = escHtml(msg) + ' <button class="toast-dismiss" aria-label="Dismiss">\u00d7</button>';
    el.querySelector(".toast-dismiss").addEventListener("click", dismissToast, { once: true });
  } else if (action) {
    el.innerHTML = escHtml(msg) + ` <button class="toast-action">${escHtml(action.label)}</button>`;
    el.querySelector(".toast-action").addEventListener("click", () => {
      dismissToast();
      action.onClick();
    }, { once: true });
  } else {
    el.textContent = msg;
  }
  el.classList.toggle("toast-error", error);
  el.classList.add("toast-visible");
  clearTimeout(_toastTimer);
  const timeout = duration != null ? duration : error ? 7000 : action ? 5000 : 2500;
  _toastTimer = setTimeout(() => {
    el.classList.remove("toast-visible");
    el.classList.remove("toast-error");
  }, timeout);
}

// --- Utilities ---

function formatDetail(detail) {
  if (Array.isArray(detail)) {
    return detail.map((e) => e.msg || JSON.stringify(e)).join("; ");
  }
  return detail || "";
}

function escHtml(str) {
  return String(str)
    .replace(/&/g, "&amp;")
    .replace(/</g, "&lt;")
    .replace(/>/g, "&gt;")
    .replace(/"/g, "&quot;");
}

// --- Confirm dialog ---

function confirmDialog(message, { okLabel = "OK", cancelLabel = "Cancel", extras = [] } = {}) {
  return new Promise((resolve) => {
    const overlay = document.getElementById("confirm-overlay");
    const msgEl = document.getElementById("confirm-msg");
    const okBtn = document.getElementById("confirm-ok");
    const cancelBtn = document.getElementById("confirm-cancel");
    const actionsEl = okBtn.parentNode;
    msgEl.textContent = message;
    okBtn.textContent = okLabel;
    cancelBtn.textContent = cancelLabel;

    // Insert extra action buttons before OK
    const extraBtns = extras.map(({ label, value }) => {
      const btn = document.createElement("button");
      btn.className = "btn-secondary";
      btn.textContent = label;
      btn.addEventListener("click", () => cleanup(value), { once: true });
      actionsEl.insertBefore(btn, okBtn);
      return btn;
    });

    overlay.style.display = "flex";
    void overlay.offsetWidth;
    overlay.classList.add("confirm-visible");

    function cleanup(result) {
      overlay.classList.remove("confirm-visible");
      setTimeout(() => { overlay.style.display = "none"; }, 150);
      okBtn.removeEventListener("click", onOk);
      cancelBtn.removeEventListener("click", onCancel);
      overlay.removeEventListener("click", onOverlay);
      extraBtns.forEach((b) => b.remove());
      resolve(result);
    }
    function onOk() { cleanup(true); }
    function onCancel() { cleanup(false); }
    function onOverlay(e) { if (e.target === overlay) cleanup(false); }

    okBtn.addEventListener("click", onOk);
    cancelBtn.addEventListener("click", onCancel);
    overlay.addEventListener("click", onOverlay);
    (extraBtns.length > 0 ? extraBtns[0] : okBtn).focus();
  });
}

// --- Health check ---

let _backendAvailable = true;
let _consecutiveHealthFailures = 0;

function setBackendAvailable(available) {
  _backendAvailable = available;
  const fab = document.getElementById("fab-add-meal");
  const submitBtn = document.querySelector("#meal-form button[type='submit']");
  const extraSubmitBtn = document.querySelector("#extra-form button[type='submit']");

  if (fab) {
    fab.disabled = !available;
    fab.style.opacity = available ? "" : "0.4";
    fab.style.cursor = available ? "" : "not-allowed";
    fab.title = available ? "" : "Backend unavailable";
  }
  if (submitBtn) {
    submitBtn.disabled = !available;
  }
  if (extraSubmitBtn) {
    extraSubmitBtn.disabled = !available;
  }

  // Remove or show the health banner
  const existing = document.getElementById("health-banner");
  if (available && existing) {
    existing.remove();
  } else if (!available && !existing) {
    showHealthBanner("Backend is unavailable \u2014 interactions are disabled until it recovers.");
  }
}

async function checkBackendHealth() {
  try {
    const res = await fetch("/health");
    if (!res.ok) {
      _consecutiveHealthFailures++;
      if (_consecutiveHealthFailures >= 2) {
        setBackendAvailable(false);
      } else {
        // Quick retry before showing banner (avoids race on initial load)
        setTimeout(checkBackendHealth, 1500);
      }
    } else {
      _consecutiveHealthFailures = 0;
      if (!_backendAvailable) {
        setBackendAvailable(true);
        // Refresh data on recovery
        fetchMeals();
      }
    }
  } catch {
    _consecutiveHealthFailures++;
    if (_consecutiveHealthFailures >= 2) {
      setBackendAvailable(false);
    } else {
      setTimeout(checkBackendHealth, 1500);
    }
  }
}

function showHealthBanner(msg) {
  if (document.getElementById("health-banner")) return;
  const banner = document.createElement("div");
  banner.id = "health-banner";
  banner.setAttribute("role", "alert");
  banner.innerHTML = `<span>${escHtml(msg)}</span><div class="health-banner-actions"><button class="health-retry-btn" aria-label="Retry connection">Retry</button><button class="health-dismiss-btn" aria-label="Dismiss">\u00d7</button></div>`;
  banner.querySelector(".health-retry-btn").addEventListener("click", async (e) => {
    const btn = e.currentTarget;
    btn.disabled = true;
    btn.textContent = "Checking\u2026";
    await checkBackendHealth();
    // Re-enable if banner still exists (backend still down)
    if (document.getElementById("health-banner")) {
      btn.disabled = false;
      btn.textContent = "Retry";
    }
  });
  banner.querySelector(".health-dismiss-btn").addEventListener("click", () => {
    banner.remove();
  });
  document.body.insertBefore(banner, document.body.firstChild);
}

// --- Keyboard shortcuts help ---

function toggleShortcutsHelp() {
  const existing = document.getElementById("shortcuts-overlay");
  if (existing && existing.style.display !== "none") {
    closeShortcutsHelp();
  } else {
    showShortcutsHelp();
  }
}

function showShortcutsHelp() {
  let overlay = document.getElementById("shortcuts-overlay");
  if (!overlay) {
    overlay = document.createElement("div");
    overlay.id = "shortcuts-overlay";
    overlay.className = "modal-overlay";
    overlay.innerHTML = `<div class="modal" style="max-width:360px">
      <div class="modal-header">
        <h3>Keyboard Shortcuts</h3>
        <button class="btn-close-modal" aria-label="Close">&times;</button>
      </div>
      <div style="padding:1.25rem">
        <table class="shortcuts-table">
          <tr><td><kbd>n</kbd></td><td>Add a new meal</td></tr>
          <tr><td><kbd>&larr;</kbd> <kbd>&rarr;</kbd></td><td>Navigate weeks</td></tr>
          <tr><td><kbd>t</kbd></td><td>Go to today</td></tr>
          <tr><td><kbd>Esc</kbd></td><td>Close modal / dialog</td></tr>
          <tr><td><kbd>?</kbd></td><td>Show this help</td></tr>
        </table>
      </div>
    </div>`;
    document.body.appendChild(overlay);
    overlay.querySelector(".btn-close-modal").addEventListener("click", closeShortcutsHelp);
    overlay.addEventListener("click", (e) => {
      if (e.target === overlay) closeShortcutsHelp();
    });
  }
  overlay.style.display = "flex";
  void overlay.offsetWidth;
  overlay.classList.add("modal-visible");
}

function closeShortcutsHelp() {
  const overlay = document.getElementById("shortcuts-overlay");
  if (!overlay) return;
  overlay.classList.remove("modal-visible");
  setTimeout(() => { overlay.style.display = "none"; }, 200);
}

// --- Init ---

document.addEventListener("DOMContentLoaded", () => {
  checkBackendHealth();
  setInterval(checkBackendHealth, 30000);
  initTabs();
  document.getElementById("meal-form").addEventListener("submit", addMeal);
  document.getElementById("extra-form").addEventListener("submit", addExtra);

  // FAB opens modal
  document.getElementById("fab-add-meal").addEventListener("click", () => {
    cancelEdit();
    const form = document.getElementById("meal-form");
    // Restore last-used day so users don't have to re-select (#125)
    const lastDay = localStorage.getItem("mise_last_day");
    if (lastDay && form) form.day.value = lastDay;
    // Pre-select meal type based on time of day (#308)
    if (form) form.meal_type.value = defaultMealType();
    openModal("Add a Meal");
  });

  // Close modal
  document.getElementById("btn-close-modal").addEventListener("click", closeModal);
  document.getElementById("meal-modal").addEventListener("click", (e) => {
    if (e.target === e.currentTarget) closeModal();
  });

  // Keyboard shortcuts
  document.addEventListener("keydown", (e) => {
    // Don't trigger shortcuts when typing in inputs
    const tag = (e.target.tagName || "").toLowerCase();
    const inInput = tag === "input" || tag === "textarea" || tag === "select" || e.target.isContentEditable;

    // Escape always works (closes modal, confirm dialog, or shortcuts help)
    if (e.key === "Escape") {
      const shortcutsHelp = document.getElementById("shortcuts-overlay");
      if (shortcutsHelp && shortcutsHelp.style.display !== "none") {
        closeShortcutsHelp();
        return;
      }
      const confirmOverlay = document.getElementById("confirm-overlay");
      if (confirmOverlay && confirmOverlay.style.display !== "none") return; // let confirm handler deal with it
      const overlay = document.getElementById("meal-modal");
      if (overlay.style.display !== "none") closeModal();
      return;
    }

    if (inInput) return;

    // "n" — open add-meal modal
    if (e.key === "n" && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      const fab = document.getElementById("fab-add-meal");
      if (fab && !fab.disabled) fab.click();
      return;
    }

    // Arrow keys — navigate weeks
    if (e.key === "ArrowLeft") {
      e.preventDefault();
      navigateWeek(-1);
      return;
    }
    if (e.key === "ArrowRight") {
      e.preventDefault();
      navigateWeek(1);
      return;
    }

    // "t" — go to today
    if (e.key === "t" && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      goToToday();
      return;
    }

    // "?" — show keyboard shortcuts help
    if (e.key === "?") {
      e.preventDefault();
      toggleShortcutsHelp();
      return;
    }
  });

  // Drag-and-drop event delegation on meals container
  const mealsContainer = document.getElementById("meals-container");
  mealsContainer.addEventListener("dragstart", onDragStart);
  mealsContainer.addEventListener("dragend", onDragEnd);
  mealsContainer.addEventListener("dragover", onDragOver);
  mealsContainer.addEventListener("dragleave", onDragLeave);
  mealsContainer.addEventListener("drop", onDrop);

  // Touch drag-and-drop for mobile
  mealsContainer.addEventListener("touchstart", onTouchStart, { passive: true });
  mealsContainer.addEventListener("touchmove", onTouchMove, { passive: false });
  mealsContainer.addEventListener("touchend", onTouchEnd);

  // Use event delegation on the stable meals section so clicks on dynamically
  // rendered delete buttons are captured even by synthetic agent-browser events.
  document.getElementById("tab-meal-plan").addEventListener("click", (e) => {
    const deleteBtn = e.target.closest(".btn-delete");
    if (deleteBtn) {
      deleteMeal(Number(deleteBtn.dataset.id));
      return;
    }
    const editBtn = e.target.closest(".btn-edit");
    if (editBtn) {
      const meal = _mealsCache.find((m) => m.id === Number(editBtn.dataset.id));
      if (meal) startEdit(meal);
      return;
    }
    const copyMealBtn = e.target.closest(".btn-copy-meal");
    if (copyMealBtn) {
      copyMeal(Number(copyMealBtn.dataset.id));
      return;
    }
    const cancelBtn = e.target.closest("#btn-cancel-edit");
    if (cancelBtn) { cancelEdit(); return; }
    const addDayBtn = e.target.closest(".btn-add-day");
    if (addDayBtn) { prefillAddMealDay(addDayBtn.dataset.day); return; }
    const clearDayBtn = e.target.closest(".btn-clear-day");
    if (clearDayBtn) { clearDay(clearDayBtn.dataset.day); return; }
    const bulkBtn = e.target.closest("#btn-bulk-add");
    if (bulkBtn) bulkAddMeals();
  });

  // Event delegation for extras delete buttons (same pattern as meal deletes)
  document.getElementById("tab-shopping").addEventListener("click", (e) => {
    const btn = e.target.closest(".btn-delete-extra");
    if (btn) deleteExtra(Number(btn.dataset.id));

    const copyBtn = e.target.closest(".btn-copy-list");
    if (copyBtn) copyShoppingList();

    const clearBtn = e.target.closest(".btn-clear-checked");
    if (clearBtn) clearChecked();
  });

  // Event delegation for shopping list checkbox toggles
  document.getElementById("shopping-list").addEventListener("change", (e) => {
    const cb = e.target.closest("input[data-item-name]");
    if (cb) toggleChecked(cb.dataset.itemName);
  });

  // Event delegation for week navigation buttons
  document.querySelector(".week-nav").addEventListener("click", (e) => {
    const navBtn = e.target.closest("[data-week-offset]");
    if (navBtn) {
      navigateWeek(Number(navBtn.dataset.weekOffset));
      return;
    }
    const todayBtn = e.target.closest("#btn-today");
    if (todayBtn) goToToday();
    const repeatBtn = e.target.closest("#btn-repeat-week");
    if (repeatBtn) repeatLastWeek();
  });

  // Auto-fill ingredients when a meal template is selected
  document.getElementById("meal-name").addEventListener("input", (e) => {
    const match = _mealTemplates.find((t) => t.name === e.target.value);
    if (match && match.ingredients) {
      const ingredientsField = document.getElementById("meal-ingredients");
      if (ingredientsField) {
        ingredientsField.value = match.ingredients;
      }
    }
  });

  // Restore "keep adding" toggle from localStorage
  const keepAddingCb = document.getElementById("keep-adding");
  keepAddingCb.checked = localStorage.getItem("mise_keep_adding") === "1";
  keepAddingCb.addEventListener("change", () => {
    localStorage.setItem("mise_keep_adding", keepAddingCb.checked ? "1" : "0");
  });

  updateWeekDisplay();
  fetchMeals();

  // Set initial view from hash (supports #shopping and #plan)
  switchTab(getTabFromHash());
});
