(() => {
  const preloader = document.querySelector(".site-preloader");
  let preloaderHidden = false;
  function hidePreloader() {
    if (!preloader || preloaderHidden) return;
    preloaderHidden = true;
    preloader.classList.add("is-hidden");
    preloader.setAttribute("aria-hidden", "true");
    window.setTimeout(() => {
      preloader.hidden = true;
    }, 320);
  }
  window.addEventListener("load", () => window.setTimeout(hidePreloader, 180), { once: true });
  window.setTimeout(hidePreloader, 3000);

  const mobileViewPopup = document.querySelector("[data-mobile-view-popup]");
  if (mobileViewPopup) {
    const mobileViewMedia = window.matchMedia("(pointer: coarse) and (max-width: 760px)");
    const popupSessionKey = "beyondbig-mobile-view-popup-seen";
    let popupTimer;
    const closeMobileViewPopup = () => {
      window.clearTimeout(popupTimer);
      mobileViewPopup.hidden = true;
      try {
        sessionStorage.setItem(popupSessionKey, "1");
      } catch (_) {
        // The popup still closes when session storage is unavailable.
      }
    };

    let popupSeen = false;
    try {
      popupSeen = sessionStorage.getItem(popupSessionKey) === "1";
    } catch (_) {
      popupSeen = false;
    }

    if (mobileViewMedia.matches && !popupSeen) {
      window.setTimeout(() => {
        mobileViewPopup.hidden = false;
        popupTimer = window.setTimeout(closeMobileViewPopup, 8000);
      }, 500);
      mobileViewPopup.querySelector("[data-mobile-view-popup-close]").addEventListener("click", closeMobileViewPopup);
    }
  }

  const donationDialog = document.querySelector("[data-donation-dialog]");
  if (donationDialog) {
    const upiQr = donationDialog.querySelector("[data-upi-qr]");
    if (upiQr && window.QRCode) {
      new window.QRCode(upiQr, {
        text: upiQr.dataset.upiUri,
        width: 146,
        height: 146,
        colorDark: "#282520",
        colorLight: "#ffffff",
        correctLevel: window.QRCode.CorrectLevel.M,
      });
    }
    document.querySelectorAll("[data-upi-mobile-link]").forEach((link) => {
      link.addEventListener("click", (event) => {
        const isMobile = window.matchMedia("(pointer: coarse), (max-width: 760px)").matches;
        if (isMobile) return;
        event.preventDefault();
        const feedback = donationDialog.querySelector("[data-upi-copy-feedback]");
        const copyButton = donationDialog.querySelector("[data-copy-upi]");
        const upiId = copyButton ? copyButton.dataset.copyUpi : "";
        if (feedback) {
          feedback.textContent = "Laptop: scan the QR with your phone or copy the UPI ID.";
        }
        if (!navigator.clipboard || !upiId) {
          if (feedback) feedback.textContent = "Laptop: scan the QR or use the UPI ID shown above.";
          return;
        }
        navigator.clipboard.writeText(upiId).then(() => {
          if (feedback) feedback.textContent = "UPI ID copied. Paste it into your phone UPI app.";
        }).catch(() => {
          if (feedback) feedback.textContent = "Could not copy. Use the UPI ID shown above.";
        });
      });
    });
    document.addEventListener("click", (event) => {
      if (event.target.closest("[data-donation-trigger]")) {
        donationDialog.showModal();
        return;
      }
      if (event.target.closest("[data-donation-close]") || event.target === donationDialog) {
        donationDialog.close();
      }
      const copyUpi = event.target.closest("[data-copy-upi]");
      if (copyUpi) {
        const feedback = donationDialog.querySelector("[data-upi-copy-feedback]");
        navigator.clipboard.writeText(copyUpi.dataset.copyUpi).then(() => {
          feedback.textContent = "UPI ID copied.";
        }).catch(() => {
          feedback.textContent = "Could not copy. Select the UPI ID manually.";
        });
      }
    });
  }

  const savedKey = "beyondbig-saved";
  const recentKey = "beyondbig-recent-searches";
  const applicationKey = "beyondbig-applications";
  const themeKey = "beyondbig-theme";
  const applicationStages = {
    interested: "Interested",
    applied: "Applied",
    assessment: "Test",
    interview: "Interview",
    offer: "Offer",
  };
  const themeToggle = document.getElementById("theme-toggle");
  const themeStatus = document.getElementById("theme-status");

  function applyTheme(theme, persist = false) {
    const isDark = theme === "dark";
    document.documentElement.dataset.theme = isDark ? "dark" : "light";
    if (themeToggle) {
      themeToggle.setAttribute("aria-pressed", String(isDark));
      themeToggle.setAttribute("aria-label", `Switch to ${isDark ? "light" : "dark"} mode`);
      themeToggle.querySelector(".theme-toggle-label").textContent = isDark ? "Light" : "Dark";
    }
    const themeColor = document.querySelector('meta[name="theme-color"]');
    if (themeColor) themeColor.content = isDark ? "#101b1a" : "#f4f8f6";
    if (!persist) return;
    try {
      localStorage.setItem(themeKey, isDark ? "dark" : "light");
      if (themeStatus) themeStatus.textContent = "";
    } catch (_) {
      if (themeStatus) themeStatus.textContent = "This browser could not save your theme choice.";
    }
  }

  if (themeToggle) {
    applyTheme(document.documentElement.dataset.theme);
    themeToggle.addEventListener("click", () => {
      const nextTheme = document.documentElement.dataset.theme === "dark" ? "light" : "dark";
      applyTheme(nextTheme, true);
    });
  }

  const getSaved = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(savedKey) || "[]");
      return Array.isArray(saved) ? saved.filter((item) => typeof item === "string") : [];
    }
    catch (_) { return []; }
  };
  const setSaved = (value) => localStorage.setItem(savedKey, JSON.stringify(value));
  const getApplications = () => {
    try {
      const saved = JSON.parse(localStorage.getItem(applicationKey) || "{}");
      if (!saved || typeof saved !== "object" || Array.isArray(saved)) return {};
      return Object.fromEntries(Object.entries(saved).filter(([, item]) =>
        item && Object.prototype.hasOwnProperty.call(applicationStages, item.stage)
      ));
    } catch (_) {
      return {};
    }
  };
  const getRecent = () => {
    try {
      const recent = JSON.parse(localStorage.getItem(recentKey) || "[]");
      return Array.isArray(recent) ? recent.filter((item) => typeof item === "string") : [];
    }
    catch (_) { return []; }
  };

  function showApplicationFeedback(message) {
    document.querySelectorAll("[data-application-feedback]").forEach((item) => {
      item.textContent = message;
    });
  }

  function saveApplicationStage(slug, stage) {
    const applications = getApplications();
    if (stage && Object.prototype.hasOwnProperty.call(applicationStages, stage)) {
      applications[slug] = { stage, updatedAt: new Date().toISOString() };
    } else {
      delete applications[slug];
    }
    try {
      localStorage.setItem(applicationKey, JSON.stringify(applications));
      updateApplicationControls();
      showApplicationFeedback(stage ? "Stage saved on this device." : "Removed from your applications.");
      return true;
    } catch (_) {
      showApplicationFeedback("Could not save this stage. Check your browser settings.");
      return false;
    }
  }

  function saveRecent(query) {
    const clean = query.trim();
    if (!clean) return;
    const recent = [clean, ...getRecent().filter((item) => item.toLowerCase() !== clean.toLowerCase())].slice(0, 5);
    localStorage.setItem(recentKey, JSON.stringify(recent));
  }

  function updateSaveButtons() {
    const saved = getSaved();
    document.querySelectorAll(".save-button").forEach((button) => {
      const isSaved = saved.includes(button.dataset.slug);
      button.classList.toggle("saved", isSaved);
      button.textContent = isSaved ? "Saved" : (button.classList.contains("detail-save") ? "Save company" : "Save");
      button.setAttribute("aria-pressed", String(isSaved));
    });
  }

  function updateApplicationControls() {
    const applications = getApplications();
    document.querySelectorAll("[data-application-stage]").forEach((select) => {
      const record = applications[select.dataset.applicationStage];
      select.value = record ? record.stage : "";
    });
  }

  function setCardExpanded(button, expanded) {
    const card = button.closest(".company-card");
    const details = document.getElementById(button.getAttribute("aria-controls"));
    if (!card || !details || !card.contains(details)) return;
    card.classList.toggle("is-expanded", expanded);
    details.hidden = !expanded;
    button.setAttribute("aria-expanded", String(expanded));
    button.setAttribute("aria-label", `${expanded ? "Hide" : "Show"} more details for ${button.dataset.companyName}`);
    const label = button.querySelector(".card-expand-label");
    const icon = button.querySelector(".card-expand-icon");
    if (label) label.textContent = expanded ? "Less" : "More";
    if (icon) {
      icon.innerHTML = expanded
        ? '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M5 12h14"/></svg>'
        : '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
    }
    card.querySelectorAll("[data-extra-branch]").forEach((branch) => { branch.hidden = !expanded; });
  }

  document.addEventListener("click", (event) => {
    const expandButton = event.target.closest("[data-card-expand]");
    if (expandButton) {
      setCardExpanded(expandButton, expandButton.getAttribute("aria-expanded") !== "true");
      return;
    }
    const card = event.target.closest(".company-card");
    if (card && !event.target.closest("a, button, input, select, textarea, label, summary")) {
      const button = card.querySelector("[data-card-expand]");
      if (button) setCardExpanded(button, button.getAttribute("aria-expanded") !== "true");
      return;
    }
    const saveButton = event.target.closest(".save-button");
    if (saveButton) {
      const saved = getSaved();
      const slug = saveButton.dataset.slug;
      setSaved(saved.includes(slug) ? saved.filter((item) => item !== slug) : [...saved, slug]);
      updateSaveButtons();
      if (window.location.pathname === "/saved" && companies.length) renderSavedCompanies();
      return;
    }
    const copyButton = event.target.closest("[data-copy-careers]");
    if (copyButton) {
      const feedback = document.querySelector("[data-copy-feedback]");
      const links = [...document.querySelectorAll(".careers-link[data-company-name]")];
      if (!links.length) {
        feedback.textContent = "There are no job links on this page to copy.";
      } else if (!navigator.clipboard || typeof navigator.clipboard.writeText !== "function") {
        feedback.textContent = "This browser cannot copy links.";
      } else {
        const text = links.map((link) => `${link.dataset.companyName}: ${link.href}`).join("\n");
        navigator.clipboard.writeText(text).then(() => {
          feedback.textContent = `Copied ${links.length} job links.`;
        }).catch(() => {
          feedback.textContent = "Could not copy the links. Check your browser settings.";
        });
      }
      return;
    }
    if (!event.target.closest(".header-search, .home-search, #company-search")) {
      document.querySelectorAll(".suggestions-dropdown").forEach((item) => item.replaceChildren());
    }
  });
  document.addEventListener("change", (event) => {
    const stageSelect = event.target.closest("[data-application-stage]");
    if (!stageSelect) return;
    if (saveApplicationStage(stageSelect.dataset.applicationStage, stageSelect.value) && window.location.pathname === "/saved") {
      renderApplications();
    }
  });
  updateSaveButtons();
  updateApplicationControls();

  function saveScrollPosition() {
    const state = history.state && typeof history.state === "object" ? history.state : {};
    const scrollY = window.scrollY;
    if (state.beyondBig === true && state.scrollY === scrollY) return;
    history.replaceState({ ...state, beyondBig: true, scrollY }, "", window.location.href);
  }

  let scrollTimer;
  window.addEventListener("scroll", () => {
    window.clearTimeout(scrollTimer);
    scrollTimer = window.setTimeout(saveScrollPosition, 180);
  }, { passive: true });
  window.addEventListener("pagehide", saveScrollPosition);

  if (!history.state || !history.state.beyondBig) {
    history.replaceState({ ...(history.state || {}), beyondBig: true, scrollY: window.scrollY }, "", window.location.href);
  }

  let companies = [];
  async function loadCompanies() {
    if (companies.length) return companies;
    const response = await fetch("/api/companies");
    if (!response.ok) throw new Error("Could not load company data");
    const result = await response.json();
    if (!Array.isArray(result)) throw new Error("Company data has an unexpected format");
    companies = result;
    return companies;
  }

  function makeElement(tag, className = "", text = null) {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== null) element.textContent = String(text);
    return element;
  }

  function safeHttpUrl(value) {
    try {
      const raw = String(value || "").trim();
      if (!/^https?:\/\//i.test(raw)) return "";
      const url = new URL(raw);
      return url.protocol === "http:" || url.protocol === "https:" ? url.href : "";
    } catch (_) {
      return "";
    }
  }

  function appendHighlightedName(target, name, query) {
    const value = String(name || "");
    const start = value.toLowerCase().indexOf(query.toLowerCase());
    if (start < 0 || !query) {
      target.textContent = value;
      return;
    }
    target.append(document.createTextNode(value.slice(0, start)));
    target.append(makeElement("b", "", value.slice(start, start + query.length)));
    target.append(document.createTextNode(value.slice(start + query.length)));
  }

  function formatCheckedAt(value) {
    const text = String(value || "").trim();
    if (!text) return "Not checked";
    if (/^\d{4}-\d{2}-\d{2}$/.test(text)) {
      const date = new Date(`${text}T00:00:00Z`);
      if (Number.isNaN(date.getTime())) return "Not checked";
      const rendered = new Intl.DateTimeFormat("en-GB", {
        timeZone: "Asia/Kolkata",
        day: "2-digit",
        month: "short",
        year: "numeric",
      }).format(date);
      return `${rendered} (date only, IST)`;
    }
    const date = new Date(text);
    if (Number.isNaN(date.getTime())) return "Not checked";
    const rendered = new Intl.DateTimeFormat("en-GB", {
      timeZone: "Asia/Kolkata",
      day: "2-digit",
      month: "short",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hour12: true,
    }).format(date);
    return `${rendered} IST`;
  }

  document.querySelectorAll(".header-search input, .home-search input, #company-search").forEach((input) => {
    const dropdown = input.parentElement.querySelector(".suggestions-dropdown");
    let activeIndex = -1;
    let results = [];

    const close = () => {
      if (dropdown) dropdown.replaceChildren();
      activeIndex = -1;
    };

    input.addEventListener("input", async () => {
      const query = input.value.trim();
      if (query.length < 2) { close(); return; }
      if (dropdown) dropdown.replaceChildren(makeElement("span", "suggestion-loading", "Loading suggestions..."));
      try {
        await loadCompanies();
      } catch (_) {
        close();
        if (dropdown) dropdown.replaceChildren(makeElement("span", "suggestion-error", "Search is not available. Try again."));
        return;
      }

      const clean = query.replace(/\b(fresher|experienced|core|it|hyderabad)\b/gi, "").trim();
      if (!clean) { close(); return; }

      if (typeof window.Fuse === "undefined") {
        const searchTerm = clean.toLowerCase();
        results = companies
          .filter((item) => [
            item.name,
            item.area,
            item.company_type,
            item.company_category,
            item.company_group_label,
            item.fresher_role,
          ].some((value) => (value || "").toLowerCase().includes(searchTerm)))
          .slice(0, 8);
      } else {
        const fuse = new Fuse(companies, {
          keys: [
            { name: "name", weight: 0.75 },
            { name: "area", weight: 0.15 },
            { name: "company_type", weight: 0.10 },
            { name: "company_category", weight: 0.10 },
            { name: "company_group_label", weight: 0.15 },
            { name: "fresher_role", weight: 0.25 },
          ],
          threshold: 0.32,
          ignoreLocation: true,
          minMatchCharLength: 2,
        });
        results = fuse.search(clean).slice(0, 8).map((entry) => entry.item);
      }

      results.sort((left, right) => {
        const leftPrefix = left.name.toLowerCase().startsWith(clean.toLowerCase()) ? 0 : 1;
        const rightPrefix = right.name.toLowerCase().startsWith(clean.toLowerCase()) ? 0 : 1;
        return leftPrefix - rightPrefix || left.name.localeCompare(right.name);
      });

      if (dropdown) {
        const exact = results.some((item) => item.name.toLowerCase() === clean.toLowerCase());
        const suggestions = document.createDocumentFragment();
        if (!exact && results.length) {
          const didYouMean = makeElement("div", "did-you-mean", "Did you mean ");
          didYouMean.append(makeElement("strong", "", results[0].name));
          didYouMean.append(document.createTextNode("?"));
          suggestions.append(didYouMean);
        }
        results.forEach((item, index) => {
          const link = makeElement("a");
          link.href = `/companies/${encodeURIComponent(item.slug)}`;
          link.setAttribute("role", "option");
          link.dataset.index = String(index);
          link.setAttribute("aria-selected", "false");
          const name = makeElement("strong");
          appendHighlightedName(name, item.name, clean);
          const details = makeElement(
            "span",
            "",
            `${item.company_group_label || ""}  -  ${String(item.track || "").toUpperCase()}  -  ${item.area || ""}`
          );
          link.append(name, details);
          suggestions.append(link);
        });
        dropdown.replaceChildren(suggestions);
      }
      activeIndex = -1;
    });

    input.addEventListener("keydown", (event) => {
      const options = dropdown ? [...dropdown.querySelectorAll("a")] : [];
      if (event.key === "ArrowDown" && options.length) {
        event.preventDefault();
        activeIndex = Math.min(activeIndex + 1, options.length - 1);
        options.forEach((option, index) => option.setAttribute("aria-selected", String(index === activeIndex)));
        options[activeIndex].scrollIntoView({ block: "nearest" });
      } else if (event.key === "ArrowUp" && options.length) {
        event.preventDefault();
        activeIndex = Math.max(activeIndex - 1, 0);
        options.forEach((option, index) => option.setAttribute("aria-selected", String(index === activeIndex)));
      } else if (event.key === "Enter") {
        if (activeIndex >= 0 && options[activeIndex]) {
          event.preventDefault();
          window.location.assign(options[activeIndex].href);
        } else if (input.form) {
          saveRecent(input.value);
        }
      } else if (event.key === "Escape") {
        close();
      }
    });
  });

  document.querySelectorAll(".home-search, .header-search").forEach((form) => {
    form.addEventListener("submit", (event) => {
      const input = form.querySelector("input");
      if (input && input.value.trim()) saveRecent(input.value);
    });
  });

  function renderRecentSearches() {
    const container = document.querySelector(".recent-searches");
    if (!container) return;
    const recent = getRecent();
    const row = container.closest(".recent-search-row");
    if (row) row.hidden = recent.length === 0;
    if (!recent.length) {
      container.replaceChildren(makeElement("span", "", "No recent searches."));
      return;
    }
    container.replaceChildren(...recent.map((item) => {
      const link = makeElement("a", "", item);
      link.href = `/companies?q=${encodeURIComponent(item)}`;
      return link;
    }));
  }
  renderRecentSearches();

  document.querySelectorAll("[data-clear-recent]").forEach((button) => {
    button.addEventListener("click", () => {
      localStorage.removeItem(recentKey);
      renderRecentSearches();
    });
  });

  document.querySelectorAll(".filter-chip").forEach((chip) => {
    chip.addEventListener("click", () => {
      const url = new URL(window.location.href);
      url.searchParams.delete(chip.dataset.filter);
      url.searchParams.delete("page");
      window.location.assign(url.pathname + url.search);
    });
  });

  async function replaceDirectory(url, push = true) {
    const main = document.querySelector("main");
    const loading = document.createElement("p");
    loading.className = "directory-loading";
    loading.setAttribute("role", "status");
    loading.textContent = "Updating results...";
    main.setAttribute("aria-busy", "true");
    main.appendChild(loading);
    try {
      const response = await fetch(url, { headers: { "X-Requested-With": "fetch" } });
      if (!response.ok) throw new Error("Failed to load directory");
      const html = await response.text();
      const nextDocument = new DOMParser().parseFromString(html, "text/html");
      const nextMain = nextDocument.querySelector("main");
      if (!nextMain) throw new Error("Invalid directory response");
      main.replaceChildren(...Array.from(nextMain.childNodes, (node) => document.importNode(node, true)));
      document.title = nextDocument.title;
      if (push) history.pushState({ beyondBig: true, scrollY: window.scrollY }, "", url);
      bindDirectoryControls();
      updateSaveButtons();
      updateApplicationControls();
    } finally {
      if (loading.parentNode) loading.remove();
      main.setAttribute("aria-busy", "false");
    }
  }

  function bindDirectoryControls() {
    const form = document.querySelector(".filters");
    if (!form) return;
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      saveRecent(new FormData(form).get("q") || "");
      replaceDirectory(`/companies?${new URLSearchParams(new FormData(form)).toString()}`).catch(() => showLoadError());
    });
    form.querySelectorAll('select[name="track"], select[name="company_group"]').forEach((select) => {
      select.addEventListener("change", () => {
        replaceDirectory(`/companies?${new URLSearchParams(new FormData(form)).toString()}`).catch(() => showLoadError());
      });
    });
    document.querySelectorAll(".pagination a").forEach((link) => {
      link.addEventListener("click", (event) => {
        event.preventDefault();
        replaceDirectory(link.href).catch(() => showLoadError());
      });
    });
  }

  function renderSavedCompanies() {
    const container = document.getElementById("saved-companies");
    const empty = document.getElementById("saved-empty");
    const count = document.getElementById("saved-count");
    if (!container || !empty) return;
    const items = getSaved()
      .map((slug) => companies.find((company) => company.slug === slug))
      .filter(Boolean);
    if (count) count.textContent = `${items.length} ${items.length === 1 ? "company" : "companies"} saved`;
    empty.hidden = items.length > 0;
    const cards = items.map((item) => {
      const card = makeElement("article", "company-card");
      const heading = makeElement("div", "card-heading");
      const avatar = makeElement("span", `company-avatar ${item.track || ""}`, (item.name || "?").slice(0, 1));
      avatar.setAttribute("aria-hidden", "true");
      const title = makeElement("div", "company-title");
      title.append(makeElement("p", "company-type", item.company_category || item.company_type || "Company"));
      const companyLink = makeElement("a", "", item.name);
      companyLink.href = `/companies/${encodeURIComponent(item.slug)}`;
      const headingText = makeElement("h3");
      headingText.append(companyLink);
      title.append(headingText);
      const expandButton = makeElement("button", "card-expand");
      expandButton.type = "button";
      expandButton.dataset.cardExpand = "";
      expandButton.dataset.companyName = item.name;
      expandButton.setAttribute("aria-expanded", "false");
      expandButton.setAttribute("aria-controls", `company-extra-${item.slug}`);
      expandButton.setAttribute("aria-label", `Show details for ${item.name}`);
      expandButton.append(
        makeElement("span", "card-expand-label", "More"),
        makeElement("span", "card-expand-icon")
      );
      const expandIcon = expandButton.querySelector(".card-expand-icon");
      expandIcon.setAttribute("aria-hidden", "true");
      expandIcon.innerHTML = '<svg class="ui-icon" viewBox="0 0 24 24" aria-hidden="true"><path d="M12 5v14M5 12h14"/></svg>';
      heading.append(avatar, title, expandButton);

      const meta = makeElement("div", "card-meta");
      meta.append(
        makeElement("span", "location", item.area || "Hyderabad"),
        makeElement("span", `company-kind-badge ${item.company_group || ""}`, item.company_group_label || "")
      );

      const hasConfirmedRole = item.fresher_status === "open" && Boolean(item.fresher_role);
      const checkedAt = formatCheckedAt(item.checked_at || item.checked_on);
      const roleStatus = makeElement(
        "p",
        `saved-role-status ${hasConfirmedRole ? "open" : "unknown"}`,
        `${hasConfirmedRole ? "Confirmed job for freshers is open" : "No confirmed job for freshers listed"}  -  Last checked: ${checkedAt}`
      );

      const careersUrl = safeHttpUrl(item.careers_url);
      const careersLink = careersUrl
        ? makeElement("a", "careers-link", "Company jobs >")
        : makeElement("span", "careers-link-unavailable", "Company jobs page not available");
      if (careersUrl) {
        careersLink.href = careersUrl;
        careersLink.target = "_blank";
        careersLink.rel = "noopener noreferrer";
      }

      const saveButton = makeElement("button", "save-button detail-save saved", "Saved");
      saveButton.type = "button";
      saveButton.dataset.slug = item.slug;
      saveButton.setAttribute("aria-pressed", "true");
      const detailLink = makeElement("a", "board-detail-link", "Details");
      detailLink.href = `/companies/${encodeURIComponent(item.slug)}`;
      const actions = makeElement("div", "card-actions");
      actions.append(careersLink, detailLink);
      const footer = makeElement("div", "card-footer");
      footer.append(saveButton, actions);

      const expanded = makeElement("div", "card-expanded-details");
      expanded.id = `company-extra-${item.slug}`;
      expanded.hidden = true;
      expanded.append(makeElement(
        "p",
        "",
        checkedAt === "Not checked"
          ? "No recent check date. Check the company website."
          : `Last checked: ${checkedAt}`
      ));
      const expandedLink = makeElement("a", "card-detail-link", "Details >");
      expandedLink.href = `/companies/${encodeURIComponent(item.slug)}`;
      expanded.append(expandedLink);

      card.append(heading, meta, roleStatus);
      if (hasConfirmedRole) card.append(makeElement("p", "fresher-role", item.fresher_role));
      card.append(footer, expanded);
      return card;
    });
    container.replaceChildren(...cards);
    updateSaveButtons();
  }

  function renderApplications() {
    const container = document.getElementById("tracked-applications");
    const empty = document.getElementById("applications-empty");
    const count = document.getElementById("application-count");
    if (!container || !empty) return;
    const records = Object.entries(getApplications())
      .map(([slug, record]) => ({
        company: companies.find((item) => item.slug === slug),
        slug,
        record,
      }))
      .filter((item) => item.company);
    if (count) count.textContent = `${records.length} ${records.length === 1 ? "application" : "applications"}`;
    empty.hidden = records.length > 0;
    const cards = records.map(({ company, slug, record }) => {
      const card = makeElement("article", "application-card");
      const hasConfirmedRole = company.fresher_status === "open" && Boolean(company.fresher_role);
      const details = makeElement("div");
      const titleLink = makeElement("a", "", hasConfirmedRole ? company.fresher_role : company.name);
      titleLink.href = `/companies/${encodeURIComponent(slug)}`;
      const title = makeElement("h3");
      title.append(titleLink);
      details.append(
        title,
        makeElement("p", "", `${company.name}  -  ${company.area || "Hyderabad"}`)
      );
      if (hasConfirmedRole && company.fresher_deadline) {
        details.append(makeElement("p", "role-deadline", `Apply by ${company.fresher_deadline}`));
      }
      const careersUrl = safeHttpUrl(company.careers_url);
      if (careersUrl) {
        const careersLink = makeElement("a", "", "Company jobs page >");
        careersLink.href = careersUrl;
        careersLink.target = "_blank";
        careersLink.rel = "noopener noreferrer";
        details.append(careersLink);
      }
      const label = makeElement("label", "", "Application status");
      const select = makeElement("select");
      select.dataset.applicationStage = slug;
      select.setAttribute("aria-label", `Application status for ${company.name}`);
      const notTracking = makeElement("option", "", "Choose a status");
      notTracking.value = "";
      select.append(notTracking);
      Object.entries(applicationStages).forEach(([value, text]) => {
        const option = makeElement("option", "", text);
        option.value = value;
        option.selected = record.stage === value;
        select.append(option);
      });
      label.append(select);
      card.append(details, label);
      return card;
    });
    container.replaceChildren(...cards);
    updateApplicationControls();
  }

  function showLoadError() {
    const existing = document.querySelector(".load-error");
    if (existing) return;
    const notice = document.createElement("p");
    notice.className = "load-error";
    notice.append(document.createTextNode("Could not load the company list. "));
    const retryButton = makeElement("button", "", "Try again");
    retryButton.type = "button";
    retryButton.addEventListener("click", () => window.location.reload());
    notice.append(retryButton);
    document.querySelector("main").appendChild(notice);
  }

  window.addEventListener("pageshow", () => {
    if (window.location.pathname !== "/companies") return;
    const state = history.state;
    if (!state || state.beyondBig !== true || typeof state.scrollY !== "number") return;
    window.requestAnimationFrame(() => {
      window.requestAnimationFrame(() => window.scrollTo({ top: state.scrollY, behavior: "instant" }));
    });
  });

  bindDirectoryControls();
  window.addEventListener("popstate", (event) => {
    replaceDirectory(window.location.href, false)
      .then(() => {
        updateSaveButtons();
        updateApplicationControls();
        if (typeof event.state?.scrollY === "number") {
          window.requestAnimationFrame(() =>
            window.scrollTo({ top: event.state.scrollY, behavior: "instant" })
          );
        }
      })
      .catch(() => showLoadError());
  });

  if (window.location.pathname === "/saved") {
    const loading = document.getElementById("saved-loading");
    const savedEmpty = document.getElementById("saved-empty");
    const applicationsEmpty = document.getElementById("applications-empty");
    if (loading) loading.hidden = false;
    loadCompanies()
      .then(() => {
        renderSavedCompanies();
        renderApplications();
      })
      .catch(() => {
        const message = "Could not load your saved companies. Try again.";
        if (savedEmpty) { savedEmpty.hidden = false; savedEmpty.textContent = message; }
        if (applicationsEmpty) { applicationsEmpty.hidden = false; applicationsEmpty.textContent = message; }
      })
      .finally(() => { if (loading) loading.hidden = true; });
  }
})();
