// Opens and closes the confirm dialogs (data-open="<dialog id>", data-close).
document.querySelectorAll("[data-open]").forEach(function (button) {
  button.addEventListener("click", function () {
    document.getElementById(button.dataset.open).showModal();
  });
});
document.querySelectorAll("[data-close]").forEach(function (button) {
  button.addEventListener("click", function () {
    button.closest("dialog").close();
  });
});

// A whole table row opens its link (rows carry data-href); real links and keys keep working as normal.
document.querySelectorAll("tr[data-href]").forEach(function (row) {
  row.addEventListener("click", function (event) {
    if (!event.target.closest("a")) {
      window.location.href = row.dataset.href;
    }
  });
});

// Picking from a filter list applies it straight away.
document.querySelectorAll("[data-autosubmit]").forEach(function (select) {
  select.addEventListener("change", function () {
    select.form.submit();
  });
});

// Venue form: find a place by name in OpenStreetMap (Nominatim) and fill in the name, address and position.
document.querySelectorAll("[data-venue-form]").forEach(function (form) {
  var dialog = document.getElementById("lookup-dialog");
  var search = dialog.querySelector("form");
  var query = dialog.querySelector("input[type=search]");
  var status = dialog.querySelector("[data-status]");
  var list = dialog.querySelector("[data-results]");
  var frame = document.getElementById("map-frame");
  var empty = document.getElementById("map-empty");
  var fields = form.elements;

  // The same box the published site uses around a pin.
  function showMap() {
    var lat = parseFloat(fields.lat.value);
    var long = parseFloat(fields.long.value);
    var ok = isFinite(lat) && isFinite(long);
    frame.hidden = !ok;
    empty.hidden = ok;
    if (ok) {
      var box = [long - 0.005, lat - 0.003, long + 0.005, lat + 0.003].map(function (n) { return n.toFixed(6); }).join(",");
      frame.src = "https://www.openstreetmap.org/export/embed.html?bbox=" + box + "&layer=mapnik&marker=" + lat + "%2C" + long;
    }
  }
  fields.lat.addEventListener("change", showMap);
  fields.long.addEventListener("change", showMap);

  // Build the address the way the existing venues are written: street, suburb, STATE postcode, country.
  function addressOf(result) {
    var a = result.address || {};
    var street = [a.house_number, a.road].filter(Boolean).join(" ");
    var suburb = a.suburb || a.town || a.village || a.city || a.city_district;
    var state = (a["ISO3166-2-lvl4"] || "").split("-")[1] || a.state;
    var region = [state, a.postcode].filter(Boolean).join(" ");
    var parts = [street, suburb, region, a.country].filter(Boolean);
    return street && suburb ? parts.join(", ") : result.display_name;
  }

  function choose(result) {
    // A found place name replaces whatever was typed, which may have been a guess.
    if (result.name) { fields.name.value = result.name; }
    fields.address.value = addressOf(result);
    fields.lat.value = Number(result.lat).toFixed(6);
    fields.long.value = Number(result.lon).toFixed(6);
    showMap();
    dialog.close();
    fields.address.focus();
  }

  function render(results) {
    list.replaceChildren();
    results.forEach(function (result) {
      var item = document.createElement("li");
      var button = document.createElement("button");
      button.type = "button";
      button.className = "result";
      var title = document.createElement("strong");
      title.textContent = result.name || addressOf(result);
      var detail = document.createElement("span");
      detail.textContent = result.display_name;
      button.append(title, detail);
      button.addEventListener("click", function () { choose(result); });
      item.append(button);
      list.append(item);
    });
  }

  function run() {
    var text = query.value.trim();
    if (!text) { status.textContent = "Type a name or address to search for."; return; }
    status.textContent = "Searching...";
    list.replaceChildren();
    fetch(form.dataset.nominatim + "?" + new URLSearchParams({ q: text, format: "jsonv2", addressdetails: "1", limit: "6" }))
      .then(function (response) {
        if (!response.ok) { throw new Error("OpenStreetMap answered " + response.status); }
        return response.json();
      })
      .then(function (results) {
        status.textContent = results.length
          ? "Pick the right one. Check the address is the building you mean."
          : "Nothing found. Try the name with the suburb, or the street address.";
        render(results);
      })
      .catch(function (error) {
        status.textContent = "The search failed (" + error.message + "). Try again, or fill the fields in by hand.";
      });
  }

  form.querySelector("[data-lookup]").addEventListener("click", function () {
    query.value = fields.name.value.trim() || fields.address.value.trim();
    status.textContent = "Searching sends this text to OpenStreetMap.";
    list.replaceChildren();
    dialog.showModal();
    query.select();
    if (query.value) { run(); }
  });
  search.addEventListener("submit", function (event) {
    event.preventDefault();
    run();
  });
});

// Event form (add page): the id is suggested from the date (letters, year, month, then b, c... if taken)
// until the person types their own. On the edit page the id is fixed, so nothing runs.
document.querySelectorAll("[data-event-form][data-suggest]").forEach(function (form) {
  var idField = form.elements.id;
  var date = form.elements.date;
  var taken = JSON.parse(form.dataset.taken || "[]");
  var typed = false;
  idField.addEventListener("input", function () { typed = idField.value !== ""; });
  date.addEventListener("change", function () {
    if (typed || !form.dataset.prefix || !date.value) { return; }
    var base = form.dataset.prefix + date.value.slice(2, 4) + date.value.slice(5, 7);
    var candidate = base;
    for (var letter = 98; taken.indexOf(candidate) !== -1 && letter <= 122; letter++) {
      candidate = base + String.fromCharCode(letter);
    }
    idField.value = candidate;
  });
});
