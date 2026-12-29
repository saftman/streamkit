(function () {
  "use strict";

  const root = document.querySelector("[data-verifier]");
  const dataNode = document.getElementById("checksums-data");
  if (!root || !dataNode) return;

  let release;
  let files;
  try {
    const parsed = JSON.parse(dataNode.textContent || "{}");
    release = parsed.release || "release";
    files = parsed.files && typeof parsed.files === "object" ? parsed.files : {};
  } catch (error) {
    return;
  }

  const input = root.querySelector("[data-verify-input]");
  const drop = root.querySelector("[data-verify-drop]");
  const result = root.querySelector("[data-verify-result]");
  const hint = document.getElementById("verify-hint");
  if (!input || !drop || !result) return;

  const lookup = {};
  Object.keys(files).forEach(function (name) {
    lookup[name.toLowerCase()] = { name: name, digest: String(files[name]).toLowerCase() };
  });

  function toHex(buffer) {
    return Array.from(new Uint8Array(buffer), function (byte) {
      return byte.toString(16).padStart(2, "0");
    }).join("");
  }

  function clearResult() {
    result.hidden = true;
    result.className = "verify-result";
    result.textContent = "";
    delete result.dataset.state;
  }

  function showResult(state, title, message, rows) {
    result.hidden = false;
    result.className = "verify-result is-" + state;
    result.dataset.state = state;
    result.textContent = "";

    const heading = document.createElement("strong");
    heading.textContent = title;
    result.appendChild(heading);

    const paragraph = document.createElement("p");
    paragraph.textContent = message;
    result.appendChild(paragraph);

    if (rows && rows.length) {
      const list = document.createElement("dl");
      rows.forEach(function (row) {
        const term = document.createElement("dt");
        term.textContent = row.label;
        const value = document.createElement("dd");
        const code = document.createElement("code");
        code.textContent = row.value;
        value.appendChild(code);
        list.appendChild(term);
        list.appendChild(value);
      });
      result.appendChild(list);
    }
  }

  function setBusy(busy) {
    root.classList.toggle("is-busy", busy);
    result.setAttribute("aria-busy", String(busy));
  }

  function verifyFile(file) {
    if (!file) return;
    const entry = lookup[String(file.name).toLowerCase()];
    if (!window.crypto || !window.crypto.subtle) {
      showResult(
        "error",
        "Automatic hashing is not available here.",
        "Open this page over HTTPS in a current browser, or verify the file in a terminal with Get-FileHash, sha256sum or shasum -a 256."
      );
      return;
    }
    clearResult();
    setBusy(true);
    showResult("working", "Calculating SHA-256…", "Reading " + file.name + " locally. Nothing is uploaded.");

    file.arrayBuffer().then(function (buffer) {
      return window.crypto.subtle.digest("SHA-256", buffer);
    }).then(function (digestBuffer) {
      const actual = toHex(digestBuffer);
      if (!entry) {
        showResult(
          "unknown",
          "This file is not listed in " + release + " SHA256SUMS.txt.",
          "Check that you selected the original release download and that its filename was not changed.",
          [{ label: "SHA-256 of your file", value: actual }]
        );
        return;
      }
      if (actual === entry.digest) {
        showResult(
          "match",
          "Checksum matches.",
          file.name + " matches the published " + release + " checksum. You can continue. Unsigned builds can still show operating-system warnings.",
          [
            { label: "Expected", value: entry.digest },
            { label: "Your file", value: actual }
          ]
        );
      } else {
        showResult(
          "mismatch",
          "Checksum does not match.",
          "Do not run this file. Delete it and download " + entry.name + " again from GitHub Releases.",
          [
            { label: "Expected", value: entry.digest },
            { label: "Your file", value: actual }
          ]
        );
      }
    }).catch(function () {
      showResult(
        "error",
        "The file could not be read.",
        "Check that the download is complete and that you have permission to read it, then try again."
      );
    }).then(function () {
      setBusy(false);
    });
  }

  input.addEventListener("change", function () {
    const file = input.files && input.files[0];
    verifyFile(file);
    input.value = "";
  });

  ["dragenter", "dragover"].forEach(function (type) {
    drop.addEventListener(type, function (event) {
      event.preventDefault();
      drop.classList.add("is-dragging");
    });
  });
  ["dragleave", "dragend", "drop"].forEach(function (type) {
    drop.addEventListener(type, function () {
      drop.classList.remove("is-dragging");
    });
  });
  drop.addEventListener("drop", function (event) {
    event.preventDefault();
    const file = event.dataTransfer && event.dataTransfer.files && event.dataTransfer.files[0];
    if (file) verifyFile(file);
  });

  if (hint) {
    hint.textContent = "Checks " + Object.keys(lookup).length + " files from " + release + ". The hash is calculated on this device; nothing is uploaded.";
  }
})();
