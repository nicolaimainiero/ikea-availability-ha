/**
 * IKEA Availability Card for Home Assistant
 *
 * Shows the in-store availability of IKEA products as a table (products ×
 * stores) including product images. The data comes from the sensors of the
 * "IKEA Availability" integration (custom_components/ikea_availability); the
 * integration also loads this file, so no dashboard resource is needed.
 *
 * type: custom:ikea-availability-card
 * # all optional – without products/stores every IKEA sensor is shown
 * stores: ["324", { id: "421", name: "Tempelhof" }]
 * products: ["00263850", { id: "20275814", name: "KALLAX" }]
 */

const CARD_VERSION = "1.2.0";
const DOMAIN = "ikea_availability";

const I18N = {
  de: {
    title: "IKEA Verfügbarkeit",
    product: "Produkt",
    updated: "Aktualisiert",
    refresh: "Aktualisieren",
    in_stock: "Auf Lager",
    low_stock: "Geringer Bestand",
    out_of_stock: "Nicht auf Lager",
    not_in_range: "Nicht im Sortiment dieses Einrichtungshauses",
    no_data: "Keine Daten",
    restock: "Wieder ab",
    no_entities:
      "Keine IKEA-Sensoren gefunden. Bitte die Integration „IKEA Availability“ einrichten (Einstellungen → Geräte & Dienste).",
    not_configured: "Nicht in der Integration eingerichtet",
    pieces: "Stück",
    delivery: "Lieferung möglich",
  },
  en: {
    title: "IKEA availability",
    product: "Product",
    updated: "Updated",
    refresh: "Refresh",
    in_stock: "In stock",
    low_stock: "Low stock",
    out_of_stock: "Out of stock",
    not_in_range: "Not sold in this store",
    no_data: "No data",
    restock: "Restock from",
    no_entities: "No IKEA sensors found. Please set up the “IKEA Availability” integration (Settings → Devices & services).",
    not_configured: "Not set up in the integration",
    pieces: "pcs",
    delivery: "Home delivery available",
  },
};

// country → language segment of ikea.com URLs (fallback: "en")
const SITE_LANG = {
  de: "de", at: "de", ch: "de", fr: "fr", be: "fr", nl: "nl", es: "es", it: "it", pt: "pt", pl: "pl",
  cz: "cs", sk: "sk", hu: "hu", se: "sv", dk: "da", no: "no", fi: "fi", jp: "ja", kr: "ko",
};

const esc = (v) =>
  String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

const normalizeId = (id) => String(id ?? "").replace(/[^0-9]/g, "");

const formatArticleNo = (id) => (id.length === 8 ? `${id.slice(0, 3)}.${id.slice(3, 6)}.${id.slice(6)}` : id);

class IkeaAvailabilityCard extends HTMLElement {
  constructor() {
    super();
    this.attachShadow({ mode: "open" });
    this._entities = []; // state objects of all IKEA sensors
    this._signature = null;
    this._loading = false;
  }

  // ---------------------------------------------------------------- config
  setConfig(config) {
    if (!config) throw new Error("Invalid configuration");
    const toList = (v) => (Array.isArray(v) ? v : v == null ? [] : String(v).split(","));

    const products = toList(config.products)
      .map((p) => (typeof p === "object" && p !== null ? { ...p, id: normalizeId(p.id) } : { id: normalizeId(p) }))
      .filter((p) => p.id);
    const stores = toList(config.stores)
      .map((s) =>
        typeof s === "object" && s !== null ? { ...s, id: String(s.id ?? s.buCode).trim() } : { id: String(s).trim() }
      )
      .filter((s) => s.id);

    this._config = {
      title: undefined,
      show_image: true,
      show_article_number: true,
      show_type: true,
      show_price: false,
      show_restock: true,
      show_stock_count: true,
      show_updated: true,
      image_size: 56,
      ...config,
      products,
      stores,
    };
    this._signature = null;
    if (this._hass) this.hass = this._hass;
    else this._render();
  }

  static getStubConfig() {
    return {};
  }

  getCardSize() {
    return 2 + (this._rows().length || 1);
  }

  getGridOptions() {
    return { columns: 12, min_columns: 6, rows: "auto" };
  }

  set hass(hass) {
    this._hass = hass;
    if (!this._config) return;
    const entities = Object.values(hass.states).filter((st) => {
      const a = st.attributes;
      if (!a || a.product_id == null || a.store_id == null) return false;
      const platform = hass.entities?.[st.entity_id]?.platform;
      return platform ? platform === DOMAIN : st.entity_id.startsWith("sensor.");
    });
    // only re-render when one of our sensors or the user's date/time profile settings changed
    const loc = hass.locale || {};
    const signature =
      JSON.stringify([loc.language, loc.time_format, loc.date_format, loc.time_zone, hass.config?.time_zone]) +
      "#" +
      entities.map((st) => `${st.entity_id}|${st.last_updated}`).join(";");
    if (signature === this._signature) return;
    this._signature = signature;
    this._entities = entities;
    this._loading = false;
    this._render();
  }

  // ------------------------------------------------------------------ i18n
  _t(key) {
    const lang = (this._config?.language || this._hass?.locale?.language || this._hass?.language || "de").slice(0, 2);
    return (I18N[lang] || I18N.en)[key] ?? I18N.en[key] ?? key;
  }

  _locale() {
    return this._hass?.locale?.language || this._hass?.language || "de";
  }

  /**
   * Formats a date as day + month (with `time` also hour + minute) following the
   * profile settings of the logged-in user (hass.locale: date_format, time_format,
   * time_zone). Every key is optional; missing keys keep the language default.
   * `utc` formats in UTC: for calendar dates without a time of day (restock date),
   * which must not be shifted by a time zone.
   */
  _formatDateTime(date, { time = true, utc = false } = {}) {
    const loc = this._hass?.locale || {};
    const serverTz = loc.time_zone === "server" ? this._hass?.config?.time_zone : undefined;
    const timeZone = utc ? "UTC" : serverTz || undefined;

    let hour12;
    if (loc.time_format === "12") hour12 = true;
    else if (loc.time_format === "24") hour12 = false;
    else if (loc.time_format === "system") {
      const hc = new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hourCycle;
      hour12 = hc === "h11" || hc === "h12";
    }

    const opts = { day: "2-digit", month: "2-digit", timeZone };
    if (time) Object.assign(opts, { hour: "2-digit", minute: "2-digit", hour12 });

    // "system": the browser's locale decides the date layout
    const locale = loc.date_format === "system" ? undefined : this._locale();
    const parts = new Intl.DateTimeFormat(locale, opts).formatToParts(date);

    // DMY/MDY/YMD: keep the locale's skeleton (separators, trailing literal, date/time
    // separator) and only swap day and month into the requested order. Only day and
    // month are shown, so YMD orders like MDY.
    const order = { DMY: ["day", "month"], MDY: ["month", "day"], YMD: ["month", "day"] }[loc.date_format];
    if (order) {
      const value = Object.fromEntries(parts.map((p) => [p.type, p.value]));
      const slots = parts.flatMap((p, i) => (p.type === "day" || p.type === "month" ? [i] : []));
      slots.forEach((i, k) => (parts[i] = { type: order[k], value: value[order[k]] }));
    }
    return parts.map((p) => p.value).join("");
  }

  // ------------------------------------------------------------------ data
  _find(productId, storeId) {
    return this._entities.find(
      (st) => normalizeId(st.attributes.product_id) === productId && String(st.attributes.store_id) === storeId
    );
  }

  /** Products to show: configured ones, or all from the integration (by name). */
  _rows() {
    if (this._config?.products?.length) return this._config.products;
    const seen = new Map();
    for (const st of this._entities) {
      const id = normalizeId(st.attributes.product_id);
      if (!seen.has(id)) seen.set(id, { id, _sort: st.attributes.product_name || id });
    }
    return [...seen.values()].sort((a, b) => a._sort.localeCompare(b._sort));
  }

  /** Stores to show: configured ones, or all from the integration (integration order). */
  _columns() {
    if (this._config?.stores?.length) return this._config.stores;
    const seen = new Map();
    for (const st of this._entities) {
      const id = String(st.attributes.store_id);
      if (!seen.has(id)) seen.set(id, { id });
    }
    return [...seen.values()];
  }

  async _refresh() {
    if (this._loading || !this._entities.length) return;
    this._loading = true;
    this._render();
    try {
      await this._hass.callService("homeassistant", "update_entity", {
        entity_id: this._entities.map((st) => st.entity_id),
      });
    } catch (err) {
      console.warn("IKEA availability refresh failed", err);
    }
    // the spinner stops with the next state update, at the latest after 15 s
    setTimeout(() => {
      if (this._loading) {
        this._loading = false;
        this._render();
      }
    }, 15000);
  }

  // ------------------------------------------------------------- rendering
  _productInfo(p) {
    const st = this._entities.find((s) => normalizeId(s.attributes.product_id) === p.id);
    const a = st?.attributes || {};
    const country = a.country || "de";
    return {
      id: p.id,
      name: p.name || a.product_name || formatArticleNo(p.id),
      type: p.type ?? a.product_type ?? "",
      image: p.image || a.entity_picture || null,
      price: p.price || a.product_price || null,
      url: p.url || a.product_url || `https://www.ikea.com/${country}/${SITE_LANG[country] || "en"}/search/?q=${p.id}`,
    };
  }

  _storeName(s) {
    if (s.name) return s.name;
    const st = this._entities.find((x) => String(x.attributes.store_id) === s.id);
    return st?.attributes.store_name || s.id;
  }

  _cell(productId, storeId) {
    const st = this._find(productId, storeId);
    if (!st) {
      return `<td class="cell"><span class="badge unknown" title="${esc(this._t("not_configured"))}">?</span></td>`;
    }
    const a = st.attributes;
    const stock = Number(st.state);
    if (st.state === "unavailable" || st.state === "unknown" || isNaN(stock)) {
      return `<td class="cell"><span class="badge unknown" title="${esc(this._t("no_data"))}">?</span></td>`;
    }

    if (!a.in_range && !stock) {
      const extra = a.home_delivery_in_range ? ` · ${this._t("delivery")}` : "";
      return `<td class="cell"><span class="badge na" title="${esc(this._t("not_in_range") + extra)}">—</span></td>`;
    }

    let cls = "high";
    let label = this._t("in_stock");
    if (a.probability === "OUT_OF_STOCK" || !stock) {
      cls = "out";
      label = this._t("out_of_stock");
    } else if (a.probability === "LOW_IN_STOCK") {
      cls = "low";
      label = this._t("low_stock");
    }

    const value = this._config.show_stock_count ? String(stock) : "";
    let restock = "";
    if (this._config.show_restock && cls === "out" && a.restock_date) {
      // "YYYY-MM-DD" is a calendar date: format it in UTC so no time zone shifts the day.
      // Older versions sent a full timestamp; that is still formatted like before.
      const plain = /^\d{4}-\d{2}-\d{2}$/.test(String(a.restock_date));
      const d = new Date(plain ? `${a.restock_date}T00:00:00Z` : a.restock_date);
      if (!isNaN(d)) {
        restock = `<div class="restock">${esc(this._t("restock"))} ${this._formatDateTime(d, {
          time: false,
          utc: plain,
        })}</div>`;
      }
    }
    const title = `${label}: ${stock} ${this._t("pieces")}`;
    return `<td class="cell"><span class="badge ${cls}" data-entity="${esc(st.entity_id)}" title="${esc(
      title
    )}"><span class="dot"></span>${esc(value)}</span>${restock}</td>`;
  }

  _render() {
    if (!this._config) return;
    const c = this._config;
    const title = c.title === undefined ? this._t("title") : c.title;
    const rows = this._rows();
    const columns = this._columns();

    let body;
    if (this._hass && !this._entities.length) {
      body = `<div class="msg">${esc(this._t("no_entities"))}</div>`;
    } else {
      const head = columns.map((s) => `<th class="store" title="${esc(s.id)}">${esc(this._storeName(s))}</th>`).join("");
      const tr = rows
        .map((p) => {
          const info = this._productInfo(p);
          const img = c.show_image
            ? `<a class="img" href="${esc(info.url)}" target="_blank" rel="noopener noreferrer">${
                info.image
                  ? `<img src="${esc(info.image)}" alt="${esc(info.name)}" loading="lazy">`
                  : `<ha-icon icon="mdi:sofa-single-outline"></ha-icon>`
              }</a>`
            : "";
          const meta = [
            c.show_type && info.type ? esc(info.type) : "",
            c.show_article_number ? esc(formatArticleNo(info.id)) : "",
            c.show_price && info.price ? esc(info.price) : "",
          ]
            .filter(Boolean)
            .join(" · ");
          return `<tr>
            <td class="product"><div class="prow">
              ${img}
              <div class="ptext">
                <a class="pname" href="${esc(info.url)}" target="_blank" rel="noopener noreferrer">${esc(info.name)}</a>
                ${meta ? `<div class="pmeta">${meta}</div>` : ""}
              </div>
            </div></td>
            ${columns.map((s) => this._cell(p.id, s.id)).join("")}
          </tr>`;
        })
        .join("");

      body = `<div class="table-wrap"><table>
          <thead><tr><th class="product-h">${esc(this._t("product"))}</th>${head}</tr></thead>
          <tbody>${tr}</tbody>
        </table></div>`;
    }

    let footer = "";
    if (c.show_updated && this._entities.length) {
      const times = this._entities.map((st) => Date.parse(st.attributes.last_refresh)).filter((t) => !isNaN(t));
      const upd = times.length ? new Date(Math.max(...times)) : null;
      const updText = upd ? `${this._t("updated")}: ${this._formatDateTime(upd)}` : "";
      footer = `<div class="footer">
          <span>${esc(updText)}</span>
          <button class="refresh ${this._loading ? "spin" : ""}" title="${esc(this._t("refresh"))}" ${
        this._loading ? "disabled" : ""
      }><ha-icon icon="mdi:refresh"></ha-icon></button>
        </div>`;
    }

    this.shadowRoot.innerHTML = `
      <style>${IkeaAvailabilityCard.styles(c)}</style>
      <ha-card>
        ${title ? `<h1 class="card-header">${esc(title)}</h1>` : ""}
        <div class="content">${body}</div>
        ${footer}
      </ha-card>`;

    this.shadowRoot.querySelector(".refresh")?.addEventListener("click", () => this._refresh());
    this.shadowRoot.querySelectorAll(".badge[data-entity]").forEach((el) =>
      el.addEventListener("click", () =>
        this.dispatchEvent(
          new CustomEvent("hass-more-info", { detail: { entityId: el.dataset.entity }, bubbles: true, composed: true })
        )
      )
    );
  }

  static styles(c) {
    const size = Number(c.image_size) || 56;
    return `
      :host { display: block; }
      ha-card { overflow: hidden; }
      .card-header { margin: 0; padding: 16px 16px 8px; font-size: var(--ha-card-header-font-size, 24px);
        font-weight: var(--ha-card-header-font-weight, 400); color: var(--ha-card-header-color, var(--primary-text-color)); }
      .content { padding: 0 16px 8px; }
      .table-wrap { overflow-x: auto; }
      table { width: 100%; border-collapse: collapse; font-size: 14px; }
      th { font-weight: 500; color: var(--secondary-text-color); text-align: center; padding: 6px 8px;
        border-bottom: 1px solid var(--divider-color); white-space: nowrap; font-size: 12px; }
      th.product-h { text-align: left; }
      td { padding: 6px 8px; border-bottom: 1px solid var(--divider-color); vertical-align: middle; }
      tbody tr:last-child td { border-bottom: none; }
      td.product { min-width: 180px; }
      .prow { display: flex; align-items: center; gap: 12px; }
      .img { flex: 0 0 ${size}px; width: ${size}px; height: ${size}px; border-radius: 8px; background: #fff;
        display: flex; align-items: center; justify-content: center; overflow: hidden;
        border: 1px solid var(--divider-color); }
      .img img { width: 100%; height: 100%; object-fit: contain; }
      .img ha-icon { color: var(--secondary-text-color); --mdc-icon-size: ${Math.round(size * 0.5)}px; }
      .ptext { min-width: 0; }
      .pname { color: var(--primary-text-color); text-decoration: none; font-weight: 600; letter-spacing: .02em; }
      .pname:hover { text-decoration: underline; }
      .pmeta { color: var(--secondary-text-color); font-size: 12px; margin-top: 2px; }
      td.cell { text-align: center; white-space: nowrap; }
      .badge { display: inline-flex; align-items: center; gap: 6px; min-width: 2.2em; justify-content: center;
        padding: 2px 10px; border-radius: 999px; font-weight: 600; font-variant-numeric: tabular-nums; }
      .badge[data-entity] { cursor: pointer; }
      .badge .dot { width: 8px; height: 8px; border-radius: 50%; background: currentColor; }
      .badge.high { color: var(--success-color, #43a047); background: color-mix(in srgb, var(--success-color, #43a047) 15%, transparent); }
      .badge.low  { color: var(--warning-color, #ffa600); background: color-mix(in srgb, var(--warning-color, #ffa600) 15%, transparent); }
      .badge.out  { color: var(--error-color, #db4437); background: color-mix(in srgb, var(--error-color, #db4437) 15%, transparent); }
      .badge.na, .badge.unknown { color: var(--disabled-text-color, #9e9e9e); }
      .restock { font-size: 11px; color: var(--secondary-text-color); margin-top: 2px; }
      .msg { padding: 8px 0 12px; color: var(--secondary-text-color); }
      .error { margin: 4px 0 8px; padding: 8px 12px; border-radius: 8px; font-size: 13px;
        color: var(--error-color, #db4437); background: color-mix(in srgb, var(--error-color, #db4437) 10%, transparent); }
      .footer { display: flex; align-items: center; justify-content: space-between; padding: 0 8px 4px 16px;
        color: var(--secondary-text-color); font-size: 12px; min-height: 40px; }
      .refresh { background: none; border: none; cursor: pointer; color: var(--secondary-text-color);
        padding: 8px; border-radius: 50%; display: flex; }
      .refresh:hover { background: var(--secondary-background-color); }
      .refresh[disabled] { cursor: default; opacity: .6; }
      .refresh.spin ha-icon { animation: spin 1s linear infinite; }
      @keyframes spin { to { transform: rotate(360deg); } }
    `;
  }
}

if (!customElements.get("ikea-availability-card")) {
  customElements.define("ikea-availability-card", IkeaAvailabilityCard);
  window.customCards = window.customCards || [];
  window.customCards.push({
    type: "ikea-availability-card",
    name: "IKEA Availability Card",
    description: "Zeigt die Verfügbarkeit von IKEA-Produkten in ausgewählten Einrichtungshäusern.",
    preview: true,
    documentationURL: "https://github.com/nicolaimainiero/ikea-availability-ha",
  });
}

console.info(`%c IKEA-AVAILABILITY-CARD %c v${CARD_VERSION} `, "color:#ffda1a;background:#0058a3;font-weight:700", "color:#0058a3;background:#ffda1a");
