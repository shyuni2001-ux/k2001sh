/* ==========================================================================
   카드한눈 (Card Glance) — Pure Custom Interactive SVG Chart Engine
   Zero external CDN dependencies. Responsive, Retina-sharp, touch-friendly.
   ========================================================================== */

(function (global) {
  "use strict";

  const SVG_NS = "http://www.w3.org/2000/svg";

  function el(tag, attrs, textContent) {
    const node = document.createElementNS(SVG_NS, tag);
    if (attrs) {
      for (const [k, v] of Object.entries(attrs)) {
        if (v !== undefined && v !== null) node.setAttribute(k, String(v));
      }
    }
    if (textContent !== undefined && textContent !== null) {
      node.textContent = String(textContent);
    }
    return node;
  }

  function formatKRW(val) {
    const n = Math.round(Number(val) || 0);
    return n.toLocaleString("ko-KR") + "원";
  }

  function formatSignedKRW(val) {
    const n = Math.round(Number(val) || 0);
    if (n > 0) return "+" + n.toLocaleString("ko-KR") + "원";
    return n.toLocaleString("ko-KR") + "원";
  }

  function formatCompactKRW(val) {
    const n = Number(val) || 0;
    const abs = Math.abs(n);
    const sign = n < 0 ? "-" : "";
    if (abs === 0) return "0";
    if (abs >= 100000000) {
      const v = abs / 100000000;
      return sign + (v >= 10 ? Math.round(v) : Number(v.toFixed(1))) + "억";
    }
    if (abs >= 10000) {
      const v = abs / 10000;
      if (v >= 100) return sign + Math.round(v).toLocaleString("ko-KR") + "만";
      if (v >= 10) return sign + Math.round(v) + "만";
      return sign + Number(v.toFixed(1)) + "만";
    }
    if (abs >= 1000) {
      return sign + Number((abs / 1000).toFixed(1)) + "천";
    }
    return sign + Math.round(abs).toString();
  }

  function formatPct(pct) {
    if (pct === null || pct === undefined || Number.isNaN(Number(pct))) return "-";
    const n = Number(pct);
    const sign = n > 0 ? "+" : "";
    return sign + n.toFixed(1) + "%";
  }

  function niceMax(rawMax) {
    if (!rawMax || rawMax <= 0) return 100000;
    const exp = Math.pow(10, Math.floor(Math.log10(rawMax)));
    const frac = rawMax / exp;
    let nice;
    if (frac <= 1.2) nice = 1.2;
    else if (frac <= 1.5) nice = 1.5;
    else if (frac <= 2) nice = 2;
    else if (frac <= 2.5) nice = 2.5;
    else if (frac <= 3) nice = 3;
    else if (frac <= 4) nice = 4;
    else if (frac <= 5) nice = 5;
    else if (frac <= 6) nice = 6;
    else if (frac <= 8) nice = 8;
    else nice = 10;
    return nice * exp;
  }

  function escapeHtml(str) {
    return String(str ?? "")
      .replace(/&/g, "&amp;")
      .replace(/</g, "&lt;")
      .replace(/>/g, "&gt;")
      .replace(/"/g, "&quot;")
      .replace(/'/g, "&#39;");
  }

  function showTooltip(tooltipEl, html, clientX, clientY) {
    if (!tooltipEl) return;
    tooltipEl.innerHTML = html;
    tooltipEl.classList.add("visible");
    tooltipEl.setAttribute("aria-hidden", "false");

    const rect = tooltipEl.getBoundingClientRect();
    const pad = 12;
    let left = clientX - rect.width / 2;
    if (left < pad) left = pad;
    if (left + rect.width > window.innerWidth - pad) {
      left = window.innerWidth - rect.width - pad;
    }
    let top = clientY - rect.height - 14;
    if (top < pad) {
      top = clientY + 18;
    }
    tooltipEl.style.left = Math.round(left) + "px";
    tooltipEl.style.top = Math.round(top) + "px";
  }

  function hideTooltip(tooltipEl) {
    if (!tooltipEl) return;
    tooltipEl.classList.remove("visible");
    tooltipEl.setAttribute("aria-hidden", "true");
  }

  function getEventCoords(evt) {
    if (evt.touches && evt.touches[0]) {
      return { x: evt.touches[0].clientX, y: evt.touches[0].clientY };
    }
    return { x: evt.clientX, y: evt.clientY };
  }

  function renderEmpty(container, message) {
    container.innerHTML = `<div class="chart-empty"><span>${escapeHtml(message || "표시할 지출 데이터가 없습니다.")}</span></div>`;
  }

  function drawGridAndYAxis(svg, { padLeft, padRight, padTop, plotH, W, maxVal, ticks = 4 }) {
    const g = el("g", { class: "chart-grid-group" });
    for (let i = 0; i <= ticks; i++) {
      const ratio = i / ticks;
      const y = padTop + plotH - ratio * plotH;
      const val = maxVal * ratio;
      g.appendChild(
        el("line", {
          x1: padLeft,
          y1: y.toFixed(1),
          x2: W - padRight,
          y2: y.toFixed(1),
          stroke: "var(--chart-grid)",
          "stroke-width": i === 0 ? "1.2" : "1"
        })
      );
      g.appendChild(
        el(
          "text",
          {
            x: padLeft - 7,
            y: (y + 3.5).toFixed(1),
            "text-anchor": "end",
            fill: "var(--text-tertiary)",
            "font-size": "10.5",
            "font-weight": "600"
          },
          formatCompactKRW(val)
        )
      );
    }
    svg.appendChild(g);
  }

  /* ========================================================================
     1. Cumulative Line Chart: 당월 vs 전월 누적 지출
     ======================================================================== */
  function renderCumulativeLineChart(container, dailySeries, opts = {}) {
    const tooltipEl = opts.tooltipEl;
    if (!Array.isArray(dailySeries) || dailySeries.length === 0) {
      renderEmpty(container, "이번 달 일별 지출 내역이 아직 없습니다.");
      return;
    }

    const maxRaw = dailySeries.reduce(
      (m, d) => Math.max(m, Number(d.current_cum) || 0, Number(d.prev_cum) || 0),
      0
    );
    if (maxRaw <= 0) {
      renderEmpty(container, "비교할 누적 지출 데이터가 없습니다.");
      return;
    }

    const W = 380;
    const H = 205;
    const padLeft = 46;
    const padRight = 14;
    const padTop = 16;
    const padBottom = 28;
    const plotW = W - padLeft - padRight;
    const plotH = H - padTop - padBottom;
    const maxVal = niceMax(maxRaw * 1.06);

    const n = dailySeries.length;
    const xAt = (idx) => (n === 1 ? padLeft + plotW / 2 : padLeft + (idx / (n - 1)) * plotW);
    const yAt = (val) => padTop + plotH - (Math.max(0, Number(val) || 0) / maxVal) * plotH;

    const svg = el("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": "당월 vs 전월 누적 지출 비교 차트"
    });

    const gradId = "cumAreaGrad-" + Math.random().toString(36).slice(2, 7);
    const defs = el("defs");
    const lg = el("linearGradient", { id: gradId, x1: "0%", y1: "0%", x2: "0%", y2: "100%" });
    lg.appendChild(el("stop", { offset: "0%", "stop-color": "var(--accent)", "stop-opacity": "0.24" }));
    lg.appendChild(el("stop", { offset: "100%", "stop-color": "var(--accent)", "stop-opacity": "0.01" }));
    defs.appendChild(lg);
    svg.appendChild(defs);

    drawGridAndYAxis(svg, { padLeft, padRight, padTop, plotH, W, maxVal, ticks: 4 });

    // Previous month dashed path
    const prevPoints = dailySeries.map((d, i) => `${xAt(i).toFixed(1)},${yAt(d.prev_cum).toFixed(1)}`);
    svg.appendChild(
      el("polyline", {
        points: prevPoints.join(" "),
        fill: "none",
        stroke: "var(--chart-line-prev)",
        "stroke-width": "2",
        "stroke-dasharray": "4 4",
        "stroke-linecap": "round",
        "stroke-linejoin": "round"
      })
    );

    // Current month solid path + area (stop at cutoffDay if provided)
    const cutoffDay = opts.cutoffDay || n;
    const curItems = dailySeries.filter((d) => Number(d.day) <= cutoffDay);
    const activeSeries = curItems.length > 0 ? curItems : dailySeries;

    const curCoords = activeSeries.map((d, i) => ({
      x: xAt(i),
      y: yAt(d.current_cum)
    }));

    if (curCoords.length > 0) {
      const lineD = curCoords
        .map((p, i) => `${i === 0 ? "M" : "L"}${p.x.toFixed(1)},${p.y.toFixed(1)}`)
        .join(" ");
      const areaD =
        lineD +
        ` L${curCoords[curCoords.length - 1].x.toFixed(1)},${(padTop + plotH).toFixed(1)}` +
        ` L${curCoords[0].x.toFixed(1)},${(padTop + plotH).toFixed(1)} Z`;

      svg.appendChild(el("path", { d: areaD, fill: `url(#${gradId})` }));
      svg.appendChild(
        el("path", {
          d: lineD,
          fill: "none",
          stroke: "var(--accent)",
          "stroke-width": "2.6",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        })
      );

      // End highlight dot on current month
      const lastP = curCoords[curCoords.length - 1];
      svg.appendChild(
        el("circle", {
          cx: lastP.x.toFixed(1),
          cy: lastP.y.toFixed(1),
          r: "4.2",
          fill: "var(--accent)",
          stroke: "var(--bg-card)",
          "stroke-width": "2"
        })
      );
    }

    // X-axis labels (1일, 10일, 20일, 말일)
    const tickDays = new Set([1, 10, 20, n]);
    dailySeries.forEach((d, idx) => {
      if (tickDays.has(Number(d.day))) {
        const anchor = idx === 0 ? "start" : idx === n - 1 ? "end" : "middle";
        svg.appendChild(
          el(
            "text",
            {
              x: xAt(idx).toFixed(1),
              y: H - 7,
              "text-anchor": anchor,
              fill: "var(--text-tertiary)",
              "font-size": "10.5",
              "font-weight": "600"
            },
            `${d.day}일`
          )
        );
      }
    });

    // Interactive hover/tap guide + circles
    const guideLine = el("line", {
      x1: 0,
      y1: padTop,
      x2: 0,
      y2: padTop + plotH,
      stroke: "var(--accent)",
      "stroke-width": "1.2",
      "stroke-dasharray": "3 3",
      opacity: "0"
    });
    const dotCur = el("circle", {
      r: "4.8",
      fill: "var(--accent)",
      stroke: "var(--bg-card)",
      "stroke-width": "2",
      opacity: "0"
    });
    const dotPrev = el("circle", {
      r: "4",
      fill: "var(--chart-line-prev)",
      stroke: "var(--bg-card)",
      "stroke-width": "2",
      opacity: "0"
    });
    svg.appendChild(guideLine);
    svg.appendChild(dotPrev);
    svg.appendChild(dotCur);

    const bandW = plotW / Math.max(1, n);
    dailySeries.forEach((d, idx) => {
      const cx = xAt(idx);
      const hit = el("rect", {
        x: Math.max(padLeft, cx - bandW / 2).toFixed(1),
        y: padTop,
        width: Math.max(8, bandW).toFixed(1),
        height: plotH,
        fill: "transparent",
        style: "cursor: pointer"
      });

      const activate = (evt) => {
        const hasCur = Number(d.day) <= cutoffDay;
        guideLine.setAttribute("x1", cx.toFixed(1));
        guideLine.setAttribute("x2", cx.toFixed(1));
        guideLine.setAttribute("opacity", "0.85");

        dotPrev.setAttribute("cx", cx.toFixed(1));
        dotPrev.setAttribute("cy", yAt(d.prev_cum).toFixed(1));
        dotPrev.setAttribute("opacity", "1");

        if (hasCur) {
          dotCur.setAttribute("cx", cx.toFixed(1));
          dotCur.setAttribute("cy", yAt(d.current_cum).toFixed(1));
          dotCur.setAttribute("opacity", "1");
        } else {
          dotCur.setAttribute("opacity", "0");
        }

        const diff = (Number(d.current_cum) || 0) - (Number(d.prev_cum) || 0);
        const curLabel = opts.currentLabel || "이번 달";
        const prevLabel = opts.prevLabel || "지난 달";
        const coords = getEventCoords(evt);
        const html = `
          <div class="tt-title">${d.day}일 누적 지출</div>
          ${
            hasCur
              ? `<div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#4D94FF"></span>${escapeHtml(curLabel)}</span><span class="tt-val">${formatKRW(d.current_cum)}</span></div>`
              : ""
          }
          <div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#94A3B8"></span>${escapeHtml(prevLabel)}</span><span class="tt-val">${formatKRW(d.prev_cum)}</span></div>
          ${
            hasCur
              ? `<div class="tt-row"><span class="tt-label">당일 지출</span><span class="tt-val">${formatKRW(d.current)}</span></div>
                 <div class="tt-row"><span class="tt-label">전월 대비</span><span class="tt-val" style="color:${diff > 0 ? "#FF7B85" : "#3DE0AA"}">${formatSignedKRW(diff)}</span></div>`
              : ""
          }
        `;
        showTooltip(tooltipEl, html, coords.x, coords.y);
      };

      hit.addEventListener("mouseenter", activate);
      hit.addEventListener("mousemove", activate);
      hit.addEventListener("touchstart", activate, { passive: true });
      svg.appendChild(hit);
    });

    svg.addEventListener("mouseleave", () => {
      guideLine.setAttribute("opacity", "0");
      dotCur.setAttribute("opacity", "0");
      dotPrev.setAttribute("opacity", "0");
      hideTooltip(tooltipEl);
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }

  /* ========================================================================
     2. Single Bar Chart: 최근 6개월 추이 / 연도별 총 지출 비교
     ======================================================================== */
  function renderSingleBarChart(container, items, opts = {}) {
    const tooltipEl = opts.tooltipEl;
    if (!Array.isArray(items) || items.length === 0) {
      renderEmpty(container, "표시할 지출 추이 데이터가 없습니다.");
      return;
    }

    const maxRaw = items.reduce((m, it) => Math.max(m, Number(it.total) || 0), 0);
    if (maxRaw <= 0) {
      renderEmpty(container, "해당 기간의 지출 내역이 없습니다.");
      return;
    }

    const W = 380;
    const H = 205;
    const padLeft = 46;
    const padRight = 12;
    const padTop = 24;
    const padBottom = 30;
    const plotW = W - padLeft - padRight;
    const plotH = H - padTop - padBottom;
    const maxVal = niceMax(maxRaw * 1.12);

    const svg = el("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": opts.ariaLabel || "기간별 지출 막대 차트"
    });

    drawGridAndYAxis(svg, { padLeft, padRight, padTop, plotH, W, maxVal, ticks: 4 });

    const n = items.length;
    const slotW = plotW / n;
    const barW = Math.min(38, Math.max(18, slotW * 0.52));

    items.forEach((it, idx) => {
      const val = Math.max(0, Number(it.total) || 0);
      const barH = (val / maxVal) * plotH;
      const cx = padLeft + slotW * idx + slotW / 2;
      const x = cx - barW / 2;
      const y = padTop + plotH - barH;
      const isHighlight = idx === opts.highlightIndex;

      const bar = el("rect", {
        x: x.toFixed(1),
        y: y.toFixed(1),
        width: barW.toFixed(1),
        height: Math.max(2, barH).toFixed(1),
        rx: "6",
        fill: isHighlight ? "var(--accent)" : "var(--chart-prev)",
        opacity: isHighlight ? "1" : "0.55",
        style: "cursor: pointer; transition: opacity 0.15s ease"
      });

      // Compact label above bar
      if (val > 0) {
        svg.appendChild(
          el(
            "text",
            {
              x: cx.toFixed(1),
              y: Math.max(12, y - 6).toFixed(1),
              "text-anchor": "middle",
              fill: isHighlight ? "var(--accent)" : "var(--text-tertiary)",
              "font-size": "10",
              "font-weight": isHighlight ? "800" : "650"
            },
            formatCompactKRW(val)
          )
        );
      }

      // X-axis label
      svg.appendChild(
        el(
          "text",
          {
            x: cx.toFixed(1),
            y: H - 9,
            "text-anchor": "middle",
            fill: isHighlight ? "var(--text-primary)" : "var(--text-tertiary)",
            "font-size": "11",
            "font-weight": isHighlight ? "800" : "600"
          },
          it.label
        )
      );

      const showInfo = (evt) => {
        bar.setAttribute("opacity", "1");
        const coords = getEventCoords(evt);
        const html = `
          <div class="tt-title">${escapeHtml(it.tooltipTitle || it.label)}</div>
          <div class="tt-row"><span class="tt-label">총 지출</span><span class="tt-val">${formatKRW(it.total)}</span></div>
          <div class="tt-row"><span class="tt-label">결제 건수</span><span class="tt-val">${Number(it.count || 0).toLocaleString("ko-KR")}건</span></div>
        `;
        showTooltip(tooltipEl, html, coords.x, coords.y);
      };

      const hit = el("rect", {
        x: (padLeft + slotW * idx).toFixed(1),
        y: padTop,
        width: slotW.toFixed(1),
        height: plotH + padBottom,
        fill: "transparent",
        style: "cursor: pointer"
      });
      hit.addEventListener("mouseenter", showInfo);
      hit.addEventListener("mousemove", showInfo);
      hit.addEventListener("touchstart", showInfo, { passive: true });
      hit.addEventListener("mouseleave", () => {
        bar.setAttribute("opacity", isHighlight ? "1" : "0.55");
        hideTooltip(tooltipEl);
      });
      if (typeof opts.onBarClick === "function") {
        hit.addEventListener("click", () => opts.onBarClick(it, idx));
      }

      svg.appendChild(bar);
      svg.appendChild(hit);
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }

  /* ========================================================================
     3. Grouped Bar Chart: 분기 올해 vs 작년 / 분기 내 월별 올해 vs 작년
     ======================================================================== */
  function renderGroupedBarChart(container, items, opts = {}) {
    const tooltipEl = opts.tooltipEl;
    if (!Array.isArray(items) || items.length === 0) {
      renderEmpty(container, "비교할 기간 데이터가 없습니다.");
      return;
    }

    const curKey = opts.currentKey || "current_year";
    const prevKey = opts.prevKey || "prev_year";
    const maxRaw = items.reduce(
      (m, it) => Math.max(m, Number(it[curKey]) || 0, Number(it[prevKey]) || 0),
      0
    );
    if (maxRaw <= 0) {
      renderEmpty(container, "비교할 지출 데이터가 없습니다.");
      return;
    }

    const W = 380;
    const H = 212;
    const padLeft = 46;
    const padRight = 12;
    const padTop = 24;
    const padBottom = 30;
    const plotW = W - padLeft - padRight;
    const plotH = H - padTop - padBottom;
    const maxVal = niceMax(maxRaw * 1.12);

    const svg = el("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": opts.ariaLabel || "올해 vs 작년 그룹 막대 비교 차트"
    });

    drawGridAndYAxis(svg, { padLeft, padRight, padTop, plotH, W, maxVal, ticks: 4 });

    const n = items.length;
    const slotW = plotW / n;
    const pairGap = 4;
    const barW = Math.min(24, Math.max(12, (slotW * 0.62 - pairGap) / 2));

    items.forEach((it, idx) => {
      const curVal = Math.max(0, Number(it[curKey]) || 0);
      const prevVal = Math.max(0, Number(it[prevKey]) || 0);
      const cx = padLeft + slotW * idx + slotW / 2;
      const isHighlight = idx === opts.highlightIndex;

      if (isHighlight) {
        svg.appendChild(
          el("rect", {
            x: (padLeft + slotW * idx + 4).toFixed(1),
            y: (padTop - 8).toFixed(1),
            width: Math.max(10, slotW - 8).toFixed(1),
            height: (plotH + 12).toFixed(1),
            rx: "12",
            fill: "var(--accent-soft)"
          })
        );
      }

      const prevH = (prevVal / maxVal) * plotH;
      const curH = (curVal / maxVal) * plotH;
      const prevX = cx - pairGap / 2 - barW;
      const curX = cx + pairGap / 2;

      svg.appendChild(
        el("rect", {
          x: prevX.toFixed(1),
          y: (padTop + plotH - prevH).toFixed(1),
          width: barW.toFixed(1),
          height: Math.max(prevVal > 0 ? 2 : 0, prevH).toFixed(1),
          rx: "5",
          fill: "var(--chart-prev)",
          opacity: "0.7"
        })
      );

      svg.appendChild(
        el("rect", {
          x: curX.toFixed(1),
          y: (padTop + plotH - curH).toFixed(1),
          width: barW.toFixed(1),
          height: Math.max(curVal > 0 ? 2 : 0, curH).toFixed(1),
          rx: "5",
          fill: "var(--accent)",
          opacity: isHighlight || opts.highlightIndex === undefined ? "1" : "0.78"
        })
      );

      if (curVal > 0) {
        svg.appendChild(
          el(
            "text",
            {
              x: (curX + barW / 2).toFixed(1),
              y: Math.max(12, padTop + plotH - curH - 5).toFixed(1),
              "text-anchor": "middle",
              fill: isHighlight ? "var(--accent)" : "var(--text-secondary)",
              "font-size": "9.5",
              "font-weight": "750"
            },
            formatCompactKRW(curVal)
          )
        );
      }

      svg.appendChild(
        el(
          "text",
          {
            x: cx.toFixed(1),
            y: H - 9,
            "text-anchor": "middle",
            fill: isHighlight ? "var(--accent)" : "var(--text-tertiary)",
            "font-size": "11.5",
            "font-weight": isHighlight ? "800" : "650"
          },
          it.label
        )
      );

      const hit = el("rect", {
        x: (padLeft + slotW * idx).toFixed(1),
        y: padTop - 8,
        width: slotW.toFixed(1),
        height: plotH + padBottom + 8,
        fill: "transparent",
        style: "cursor: pointer"
      });

      const showInfo = (evt) => {
        const diff = curVal - prevVal;
        const pct = prevVal > 0 ? (diff / prevVal) * 100 : null;
        const coords = getEventCoords(evt);
        const curLbl = opts.currentLabel || "올해";
        const prevLbl = opts.prevLabel || "작년";
        const html = `
          <div class="tt-title">${escapeHtml(it.label)} 비교</div>
          <div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#4D94FF"></span>${escapeHtml(curLbl)}</span><span class="tt-val">${formatKRW(curVal)}</span></div>
          <div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#94A3B8"></span>${escapeHtml(prevLbl)}</span><span class="tt-val">${formatKRW(prevVal)}</span></div>
          <div class="tt-row"><span class="tt-label">전년 대비</span><span class="tt-val" style="color:${diff > 0 ? "#FF7B85" : "#3DE0AA"}">${formatSignedKRW(diff)}${pct !== null ? ` (${formatPct(pct)})` : ""}</span></div>
          <div class="tt-row"><span class="tt-label">결제 건수</span><span class="tt-val">${Number(it.count || 0).toLocaleString("ko-KR")}건</span></div>
        `;
        showTooltip(tooltipEl, html, coords.x, coords.y);
      };

      hit.addEventListener("mouseenter", showInfo);
      hit.addEventListener("mousemove", showInfo);
      hit.addEventListener("touchstart", showInfo, { passive: true });
      hit.addEventListener("mouseleave", () => hideTooltip(tooltipEl));
      if (typeof opts.onBarClick === "function") {
        hit.addEventListener("click", () => opts.onBarClick(it, idx));
      }
      svg.appendChild(hit);
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }

  /* ========================================================================
     4. Yearly Monthly Combo Chart: 1~12월 올해 막대 + 작년 비교 라인
     ======================================================================== */
  function renderYearlyMonthlyChart(container, items, opts = {}) {
    const tooltipEl = opts.tooltipEl;
    if (!Array.isArray(items) || items.length === 0) {
      renderEmpty(container, "월별 연간 데이터가 없습니다.");
      return;
    }

    const maxRaw = items.reduce(
      (m, it) => Math.max(m, Number(it.current_year) || 0, Number(it.prev_year) || 0),
      0
    );
    if (maxRaw <= 0) {
      renderEmpty(container, "해당 연도의 지출 내역이 없습니다.");
      return;
    }

    const W = 380;
    const H = 212;
    const padLeft = 46;
    const padRight = 10;
    const padTop = 18;
    const padBottom = 30;
    const plotW = W - padLeft - padRight;
    const plotH = H - padTop - padBottom;
    const maxVal = niceMax(maxRaw * 1.1);

    const svg = el("svg", {
      class: "chart-svg",
      viewBox: `0 0 ${W} ${H}`,
      role: "img",
      "aria-label": "1월~12월 올해 vs 작년 월별 지출 비교 차트"
    });

    drawGridAndYAxis(svg, { padLeft, padRight, padTop, plotH, W, maxVal, ticks: 4 });

    const n = items.length;
    const slotW = plotW / n;
    const barW = Math.min(18, slotW * 0.56);
    const xAt = (idx) => padLeft + slotW * idx + slotW / 2;
    const yAt = (val) => padTop + plotH - (Math.max(0, Number(val) || 0) / maxVal) * plotH;

    // Bars for current year
    const bars = [];
    items.forEach((it, idx) => {
      const curVal = Math.max(0, Number(it.current_year) || 0);
      const cx = xAt(idx);
      const barH = (curVal / maxVal) * plotH;
      const bar = el("rect", {
        x: (cx - barW / 2).toFixed(1),
        y: (padTop + plotH - barH).toFixed(1),
        width: barW.toFixed(1),
        height: Math.max(curVal > 0 ? 2 : 0, barH).toFixed(1),
        rx: "4",
        fill: "var(--accent)",
        opacity: "0.86",
        style: "transition: opacity 0.14s ease"
      });
      bars.push(bar);
      svg.appendChild(bar);

      svg.appendChild(
        el(
          "text",
          {
            x: cx.toFixed(1),
            y: H - 9,
            "text-anchor": "middle",
            fill: "var(--text-tertiary)",
            "font-size": "10",
            "font-weight": "650"
          },
          String(it.month)
        )
      );
    });

    // Previous year comparison line + dots
    const hasPrev = items.some((it) => Number(it.prev_year) > 0);
    if (hasPrev) {
      const pts = items.map((it, i) => `${xAt(i).toFixed(1)},${yAt(it.prev_year).toFixed(1)}`).join(" ");
      svg.appendChild(
        el("polyline", {
          points: pts,
          fill: "none",
          stroke: "#F59F00",
          "stroke-width": "2.2",
          "stroke-linecap": "round",
          "stroke-linejoin": "round"
        })
      );
      items.forEach((it, i) => {
        svg.appendChild(
          el("circle", {
            cx: xAt(i).toFixed(1),
            cy: yAt(it.prev_year).toFixed(1),
            r: "3",
            fill: "#F59F00",
            stroke: "var(--bg-card)",
            "stroke-width": "1.5"
          })
        );
      });
    }

    // Interactive hit bands
    items.forEach((it, idx) => {
      const hit = el("rect", {
        x: (padLeft + slotW * idx).toFixed(1),
        y: padTop,
        width: slotW.toFixed(1),
        height: plotH + padBottom,
        fill: "transparent",
        style: "cursor: pointer"
      });

      const showInfo = (evt) => {
        bars.forEach((b, j) => b.setAttribute("opacity", j === idx ? "1" : "0.45"));
        const curVal = Number(it.current_year) || 0;
        const prevVal = Number(it.prev_year) || 0;
        const diff = curVal - prevVal;
        const pct = prevVal > 0 ? (diff / prevVal) * 100 : null;
        const coords = getEventCoords(evt);
        const curLbl = opts.currentLabel || "올해";
        const prevLbl = opts.prevLabel || "작년";
        const html = `
          <div class="tt-title">${escapeHtml(it.label || it.month + "월")}</div>
          <div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#4D94FF"></span>${escapeHtml(curLbl)}</span><span class="tt-val">${formatKRW(curVal)}</span></div>
          <div class="tt-row"><span class="tt-label"><span class="tt-dot" style="background:#F59F00"></span>${escapeHtml(prevLbl)}</span><span class="tt-val">${formatKRW(prevVal)}</span></div>
          ${
            prevVal > 0
              ? `<div class="tt-row"><span class="tt-label">전년 대비</span><span class="tt-val" style="color:${diff > 0 ? "#FF7B85" : "#3DE0AA"}">${formatSignedKRW(diff)} (${formatPct(pct)})</span></div>`
              : ""
          }
          <div class="tt-row"><span class="tt-label">결제 건수</span><span class="tt-val">${Number(it.count || 0).toLocaleString("ko-KR")}건</span></div>
        `;
        showTooltip(tooltipEl, html, coords.x, coords.y);
      };

      hit.addEventListener("mouseenter", showInfo);
      hit.addEventListener("mousemove", showInfo);
      hit.addEventListener("touchstart", showInfo, { passive: true });
      hit.addEventListener("mouseleave", () => {
        bars.forEach((b) => b.setAttribute("opacity", "0.86"));
        hideTooltip(tooltipEl);
      });
      if (typeof opts.onBarClick === "function") {
        hit.addEventListener("click", () => opts.onBarClick(it, idx));
      }
      svg.appendChild(hit);
    });

    container.innerHTML = "";
    container.appendChild(svg);
  }

  /* ========================================================================
     5. Interactive Donut Chart: 카테고리별 지출
     ======================================================================== */
  function renderDonutChart(container, categories, opts = {}) {
    const valid = (categories || []).filter((c) => Number(c.total) > 0);
    const total = valid.reduce((s, c) => s + Number(c.total), 0);
    if (valid.length === 0 || total <= 0) {
      container.innerHTML = `<div class="chart-empty" style="height:184px;border-radius:50%;"><span>지출 없음</span></div>`;
      return { highlight: () => {} };
    }

    const size = 184;
    const cx = size / 2;
    const cy = size / 2;
    const radius = 68;
    const strokeW = 24;
    const circumference = 2 * Math.PI * radius;

    const svg = el("svg", {
      viewBox: `0 0 ${size} ${size}`,
      width: size,
      height: size,
      class: "chart-svg",
      role: "img",
      "aria-label": "카테고리별 지출 도넛 차트"
    });

    // Background ring
    svg.appendChild(
      el("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        stroke: "var(--bg-elevated)",
        "stroke-width": strokeW
      })
    );

    const colorMap = opts.colorMap || {};
    const gap = valid.length > 1 ? 2.4 : 0;
    let offsetAcc = 0;
    const segNodes = [];

    const centerLabel = el(
      "text",
      {
        x: cx,
        y: cy - 8,
        "text-anchor": "middle",
        fill: "var(--text-tertiary)",
        "font-size": "11.5",
        "font-weight": "700"
      },
      "총 지출"
    );
    const centerVal = el(
      "text",
      {
        x: cx,
        y: cy + 13,
        "text-anchor": "middle",
        fill: "var(--text-primary)",
        "font-size": "15",
        "font-weight": "850"
      },
      formatCompactKRW(total) + "원"
    );
    const centerSub = el(
      "text",
      {
        x: cx,
        y: cy + 29,
        "text-anchor": "middle",
        fill: "var(--accent)",
        "font-size": "11",
        "font-weight": "750"
      },
      ""
    );

    function highlight(activeIdx) {
      segNodes.forEach((node, idx) => {
        if (activeIdx === null || activeIdx === undefined) {
          node.setAttribute("opacity", "1");
          node.setAttribute("stroke-width", String(strokeW));
        } else if (idx === activeIdx) {
          node.setAttribute("opacity", "1");
          node.setAttribute("stroke-width", String(strokeW + 4));
        } else {
          node.setAttribute("opacity", "0.38");
          node.setAttribute("stroke-width", String(strokeW));
        }
      });

      if (activeIdx === null || activeIdx === undefined || !valid[activeIdx]) {
        centerLabel.textContent = "총 지출";
        centerVal.textContent = formatCompactKRW(total) + "원";
        centerSub.textContent = "";
      } else {
        const item = valid[activeIdx];
        centerLabel.textContent = item.category;
        centerVal.textContent = formatCompactKRW(item.total) + "원";
        centerSub.textContent = `${Number(item.pct || 0).toFixed(1)}%`;
      }

      if (typeof opts.onHighlight === "function") {
        opts.onHighlight(activeIdx);
      }
    }

    valid.forEach((cat, idx) => {
      const ratio = Number(cat.total) / total;
      const segLen = Math.max(0, ratio * circumference - gap);
      const circle = el("circle", {
        cx,
        cy,
        r: radius,
        fill: "none",
        stroke: colorMap[cat.category] || "#3182F6",
        "stroke-width": strokeW,
        "stroke-dasharray": `${segLen.toFixed(2)} ${(circumference - segLen).toFixed(2)}`,
        "stroke-dashoffset": (-offsetAcc).toFixed(2),
        transform: `rotate(-90 ${cx} ${cy})`,
        style: "cursor: pointer; transition: stroke-width 0.16s ease, opacity 0.16s ease"
      });

      offsetAcc += ratio * circumference;
      segNodes.push(circle);

      circle.addEventListener("mouseenter", () => highlight(idx));
      circle.addEventListener("mouseleave", () => highlight(null));
      circle.addEventListener("click", () => {
        highlight(idx);
        if (typeof opts.onSelectCategory === "function") {
          opts.onSelectCategory(cat.category);
        }
      });

      svg.appendChild(circle);
    });

    svg.appendChild(centerLabel);
    svg.appendChild(centerVal);
    svg.appendChild(centerSub);

    container.innerHTML = "";
    container.appendChild(svg);

    return { highlight };
  }

  global.CardCharts = {
    formatKRW,
    formatSignedKRW,
    formatCompactKRW,
    formatPct,
    hideTooltip,
    renderCumulativeLineChart,
    renderSingleBarChart,
    renderGroupedBarChart,
    renderYearlyMonthlyChart,
    renderDonutChart
  };
})(window);
