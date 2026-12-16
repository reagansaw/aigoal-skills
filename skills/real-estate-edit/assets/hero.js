/* Reusable 9:16 title layout. Load before registering the paused timeline.
   Keep the root and the actual picture in the same blending group. */
(function (g) {
  const clamp = (x) => Math.min(1, Math.max(0, x)),
    ease = (x) => 1 - (1 - clamp(x)) ** 3;
  function mount(
    root,
    shots,
    { width = 1080, height = 1920, font = "Arial, sans-serif", track = 5 } = {},
  ) {
    const items = [],
      ctx = document.createElement("canvas").getContext("2d");
    shots.forEach((s, i) => {
      const { start, end, lines } = s;
      if (
        !(end > start && Number.isFinite(start) && Number.isFinite(end)) ||
        !lines?.length
      )
        throw Error("Check shot " + i);
      lines.forEach((r, j) => {
        const el = document.createElement("span");
        el.id = (s.id || "property-" + i) + "-" + j;
        el.textContent = r.text;
        el.className = "clip property-type";
        Object.assign(el.dataset, {
          start: String(start),
          duration: String(end - start),
          trackIndex: String(track + j),
        });
        const align = r.align || "center",
          factor = align === "center" ? 0.5 : align === "right" ? 1 : 0;
        const family = r.font || font,
          weight = r.weight || 850,
          style = r.italic ? "italic" : "normal";
        const trackEm = r.tracking ?? -0.035;
        ctx.font = style + " " + weight + " 100px " + family;
        const measured =
          ctx.measureText(r.text).width / 100 +
          Array.from(r.text).length * trackEm;
        const size = Math.min(
          r.size * width,
          ((r.max || 0.79) * width) / Math.max(0.01, measured),
        );
        if (!Number.isFinite(size) || size <= 0)
          throw Error("Check font size for " + el.id);
        Object.assign(el.style, {
          position: "absolute",
          zIndex: String(r.z || 5),
          whiteSpace: "pre",
          pointerEvents: "none",
          fontFamily: family,
          fontStyle: style,
          fontWeight: weight,
          fontSize: size + "px",
          lineHeight: "1",
          letterSpacing: trackEm + "em",
          left: 100 * r.x + "%",
          top: 100 * r.y + "%",
          transformOrigin: 100 * factor + "% 50%",
          opacity: "0",
          margin: 0,
          padding: 0,
        });
        root.appendChild(el);
        items.push({ el, r, s, factor });
      });
    });
    function draw(t, mode = "auto") {
      for (const { el, r, s, factor } of items) {
        const a = s.start + (r.delay || 0),
          enter = ease((t - a) / (r.rise || 0.17)),
          leave = clamp((s.end - t) / 0.12);
        const ink = r.ink || "white",
          kind = r.hero && ["negative", "solid"].includes(mode) ? mode : ink;
        const neg = kind === "negative",
          outline = kind === "outline";
        el.style.mixBlendMode = neg ? "difference" : "normal";
        el.style.color = neg
          ? "#fff"
          : outline
            ? "transparent"
            : kind === "solid"
              ? r.solid || "#ffba75"
              : kind;
        el.style.webkitTextStroke = outline
          ? 0.0026 * width + "px #fff"
          : "0px";
        el.style.textShadow =
          neg || outline ? "none" : "0 2px " + 0.012 * width + "px #100d0a66";
        el.style.opacity = String(mode === "clean" ? 0 : enter * leave);
        el.style.transform =
          "translate(" +
          -100 * factor +
          "%,-50%) translateY(" +
          (1 - enter) * width * 0.029 +
          "px) scale(" +
          (1 + 0.045 * (1 - enter)) +
          ")";
      }
    }
    draw(-1);
    return {
      draw,
      items,
      destroy() {
        items.forEach((x) => x.el.remove());
      },
    };
  }
  g.PropertyType = { mount };
})(window);
