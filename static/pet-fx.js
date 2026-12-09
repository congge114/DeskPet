(() => {
    "use strict";

    const MAX_PARTICLES = 24;
    const TAU = Math.PI * 2;
    const PINK = "#F7B9D0";
    const BLUE = "#BFE4FA";
    const LAVENDER = "#D9CDF6";
    const CREAM = "#FFF0B6";
    const WHITE = "#F8F6FF";
    const fx = new Map();
    const props = new Map();
    const registerFx = (type, fn) => fx.set(type, fn);
    const registerProp = (id, fn) => props.set(id, fn);
    const hasFx = (type) => fx.has(type);
    const hasProp = (id) => props.has(id);
    const listFx = () => [...fx.keys()].sort();
    const listProps = () => [...props.keys()].sort();
    const unit = (value) => value - Math.floor(value);

    function anchorPoint(anchor, { w, size, center, starY, floor, mouth, dx = 0, dy = 0 }) {
        let x = center, y = starY + size * .10;
        switch (anchor) {
            case "hand": x += size * .31; y = starY + size * .14; break;
            case "head": y = starY - size * .08; break;
            case "side": x += size * .36; y = starY; break;
            case "floor": x += size * .30; y = floor - size * .10; break;
            case "mouth": x = mouth.x + size * .20; y = mouth.y + size * .15; break;
        }
        const margin = Math.min(size * .12, w * .5);
        return { x: Math.max(margin, Math.min(w - margin, x + dx * size)), y: y + dy * size };
    }

    function drawFx(ctx, spec, env) {
        try {
            const drawer = fx.get(spec?.type);
            if (!drawer) return;
            const frame = env.reducedMotion ? { ...env, t: 0, time: 0 } : env;
            ctx.save();
            try {
                ctx.globalAlpha = (ctx.globalAlpha ?? 1) * frame.fade;
                const count = spec.count == null ? undefined : Math.max(0, Math.min(MAX_PARTICLES, Math.trunc(spec.count))) || 0;
                drawer(ctx, count === undefined ? spec : { ...spec, count }, frame);
            } finally {
                ctx.restore();
            }
        } catch {
            // A malformed effect must not interrupt rendering.
        }
    }

    function drawFxList(ctx, specs, env) {
        if (!Array.isArray(specs)) return;
        for (const spec of specs) drawFx(ctx, spec, env);
    }

    function pastel(value) {
        if (typeof value !== "string" || !/^#(?:[\da-f]{3}|[\da-f]{6})$/i.test(value)) return null;
        const rgb = value.length === 4
            ? [...value.slice(1)].map((part) => part.repeat(2))
            : value.slice(1).match(/../g);
        return "#" + rgb.map((part) => {
            const channel = parseInt(part, 16);
            return Math.max(channel, 112).toString(16).padStart(2, "0");
        }).join("");
    }

    function color(spec, env, index, fallback) {
        const colors = spec.colors;
        return pastel(colors?.[index % colors.length]) ?? pastel(spec.color) ?? pastel(env.accent) ?? fallback;
    }

    function geometry(spec, env, anchor) {
        const point = anchorPoint(spec.anchor ?? anchor, { ...env, dx: spec.dx, dy: spec.dy });
        return { ...point, size: env.size * Math.max(0, spec.scale ?? 1), t: env.t * (spec.speed ?? 1) };
    }

    function particles(spec, fallback, draw) {
        const count = spec.count ?? fallback;
        for (let i = 0; i < count; i++) draw(i, count);
    }

    function oval(ctx, x, y, rx, ry, fill, stroke) {
        ctx.beginPath();
        ctx.ellipse(x, y, rx, ry, 0, 0, TAU);
        if (fill) {
            ctx.fillStyle = fill;
            ctx.fill();
        }
        if (stroke) {
            ctx.strokeStyle = stroke;
            ctx.stroke();
        }
    }

    function line(ctx, x, y, endX, endY, ink, width) {
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(endX, endY);
        ctx.strokeStyle = ink;
        ctx.lineWidth = width;
        ctx.lineCap = "round";
        ctx.stroke();
    }

    function glyph(ctx, text, x, y, size, ink) {
        ctx.font = `600 ${Math.round(size)}px -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif`;
        ctx.fillStyle = ink;
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(text, x, y);
    }

    registerFx("orbit", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "center");
        particles(spec, 5, (i, count) => {
            const angle = t * 2 + TAU * i / count;
            glyph(ctx, spec.glyphs?.[i % spec.glyphs.length] ?? "✦",
                x + Math.cos(angle) * size * .29, y + Math.sin(angle) * size * .15,
                size * (.07 + .02 * Math.sin(angle)), color(spec, env, i, CREAM));
        });
    });

    function risingText(glyphs, count, ink) {
        return (ctx, spec, env) => {
            const { x, y, size, t } = geometry(spec, env, "head");
            const marks = spec.glyphs?.length ? spec.glyphs : glyphs;
            particles(spec, count, (i, total) => {
                const phase = unit(t * .55 + (i + .5) / total);
                glyph(ctx, spec.text ?? marks[i % marks.length], x + size * (.19 * phase + .04 * Math.sin(i)),
                    y - size * .22 * phase, size * (.075 + .045 * phase), color(spec, env, i, ink));
            });
        };
    }

    registerFx("symbols", risingText(["✧", "♪", "♡"], 3, PINK));
    registerFx("zzz", risingText(["z", "Z"], 3, LAVENDER));

    registerFx("badge", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "side");
        const cycle = spec.cycle > 0 ? spec.cycle : 1;
        const textIndex = spec.texts?.length ? Math.floor(t / cycle) % spec.texts.length : 0;
        const text = String(spec.texts?.[textIndex] ?? spec.text ?? spec.glyphs?.[0] ?? "✦");
        const fontSize = size * .085;
        ctx.font = `600 ${Math.round(fontSize)}px -apple-system, BlinkMacSystemFont, "SF Pro Text", sans-serif`;
        const measured = ctx.measureText?.(text)?.width;
        const w = (Number.isFinite(measured) ? measured : text.length * fontSize * .72) + fontSize * 1.1;
        const h = fontSize * 1.65;
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x - w * .5, y - h * .5, w, h, h * .5);
        else ctx.rect(x - w * .5, y - h * .5, w, h);
        ctx.fillStyle = spec.fill ?? WHITE;
        ctx.fill();
        ctx.strokeStyle = color(spec, env, 0, LAVENDER);
        ctx.lineWidth = 1;
        ctx.stroke();
        ctx.fillStyle = spec.ink ?? "#5E5486";
        ctx.textAlign = "center";
        ctx.textBaseline = "middle";
        ctx.fillText(text, x, y + .5);
    });

    registerFx("rain", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "head");
        const palette = { hearts: PINK, coin: CREAM, snowflake: BLUE, petals: PINK };
        const shapeEnv = { accent: palette[spec.shape] };
        ctx.lineWidth = 1;
        particles(spec, 6, (i, count) => {
            const phase = unit(t * 1.4 + i * .37);
            const px = x + ((i + .5) / count - .5) * size * .5;
            const py = y + phase * size * .43;
            const r = size * .027;
            switch (spec.shape) {
                case "hearts":
                    heart(ctx, px, py, r, color(spec, shapeEnv, i, PINK));
                    break;
                case "coin":
                    oval(ctx, px, py, r * (.5 + .5 * Math.abs(Math.cos(phase * TAU))), r,
                        color(spec, shapeEnv, i, CREAM), "#B88D51");
                    break;
                case "snowflake":
                    snowflake(ctx, px, py, r, color(spec, shapeEnv, i, BLUE), size * .007);
                    break;
                case "petals":
                    ctx.beginPath();
                    ctx.ellipse(px, py, r * .6, r, phase * TAU, 0, TAU);
                    ctx.fillStyle = color(spec, shapeEnv, i, PINK);
                    ctx.fill();
                    break;
                default:
                    line(ctx, px, py, px - size * .018, py + size * .05, color(spec, env, i, BLUE), size * .012);
            }
        });
    });

    registerFx("sweat", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "side");
        particles(spec, 2, (i) => {
            const phase = unit(t + i * .34);
            const px = x + size * .035 * i;
            const py = y + size * (.13 * phase - .06);
            ctx.beginPath();
            ctx.moveTo(px, py - size * .05);
            ctx.quadraticCurveTo(px + size * .07, py + size * .04, px, py + size * .04);
            ctx.quadraticCurveTo(px - size * .04, py + size * .035, px, py - size * .05);
            ctx.fillStyle = color(spec, env, i, BLUE);
            ctx.fill();
        });
    });

    registerFx("steam", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "hand");
        particles(spec, 3, (i, count) => {
            const px = x + size * .16 * ((i + .5) / count - .5);
            const sway = Math.sin(t * 3 + i) * size * .06;
            ctx.beginPath();
            ctx.moveTo(px, y);
            ctx.bezierCurveTo(px + sway, y - size * .08, px - sway, y - size * .10, px, y - size * .19);
            ctx.strokeStyle = color(spec, env, i, WHITE);
            ctx.lineWidth = size * .014;
            ctx.stroke();
        });
    });

    registerFx("blush", (ctx, spec, env) => {
        const { x, y, size } = geometry(spec, env, "center");
        for (const side of [-1, 1]) {
            oval(ctx, x + side * size * .19, y + size * .08, size * .075, size * .034,
                color(spec, env, side < 0 ? 0 : 1, PINK));
        }
    });

    registerFx("bubbles", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "mouth");
        ctx.lineWidth = size * .011;
        particles(spec, 4, (i, count) => {
            const phase = unit(t * .62 + (i + .5) / count);
            const r = size * (.019 + .023 * phase);
            const px = x + Math.sin(i + phase * 2) * size * .06;
            const py = y - size * .27 * phase;
            oval(ctx, px, py, r, r, null, color(spec, env, i, BLUE));
        });
    });

    registerFx("pulseRing", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "center");
        ctx.lineWidth = size * .013;
        particles(spec, 2, (i, count) => {
            const r = size * (.15 + .23 * unit(t * .7 + i / count));
            oval(ctx, x, y, r, r * .69, null, color(spec, env, i, LAVENDER));
        });
    });

    registerFx("beam", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "hand");
        const length = Math.min(size * (.25 + .04 * Math.sin(t * 5)), env.w - x);
        ctx.beginPath();
        ctx.moveTo(x, y);
        ctx.lineTo(x + length, y - size * .10);
        ctx.lineTo(x + length, y + size * .06);
        ctx.closePath();
        ctx.fillStyle = color(spec, env, 0, CREAM);
        ctx.fill();
    });

    registerFx("trail", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "side");
        particles(spec, 5, (i, count) => {
            const phase = unit(t * .8 + i / count);
            const r = size * (.035 - .021 * phase);
            oval(ctx, x - size * .24 * phase, y + size * .08 * Math.sin(phase * Math.PI), r, r,
                color(spec, env, i, LAVENDER));
        });
    });

    registerFx("afterimage", (_ctx, spec, env) => {
        const scale = Math.max(0, spec.scale ?? 1);
        const t = env.t * (spec.speed ?? 1);
        env.drawGhost?.((spec.dx ?? 0) - (.15 + .02 * Math.sin(t * 4)) * scale, .17);
        env.drawGhost?.((spec.dx ?? 0) - (.08 + .01 * Math.sin(t * 4)) * scale, .29);
    });

    registerFx("shockLines", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "head");
        particles(spec, 5, (i, count) => {
            const angle = Math.PI * (1 + (i + .5) / count);
            const inner = size * .12;
            const outer = size * (.21 + .015 * Math.sin(t * 7 + i));
            const dx = Math.cos(angle), dy = Math.sin(angle);
            line(ctx, x + dx * inner, y + dy * inner, x + dx * outer, y + dy * outer,
                color(spec, env, i, CREAM), size * .015);
        });
    });

    registerFx("speedLines", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "side");
        particles(spec, 4, (i, count) => {
            const py = y + size * .28 * ((i + .5) / count - .5);
            const px = x - size * .12 * unit(t * 2 + i * .47);
            line(ctx, px, py, px - size * (.11 + .04 * (i % 2)), py, color(spec, env, i, BLUE), size * .013);
        });
    });

    registerFx("thoughtBubble", (ctx, spec, env) => {
        const { x, y, size } = geometry(spec, env, "head");
        const ink = color(spec, env, 0, WHITE);
        oval(ctx, x, y, size * .13, size * .089, ink);
        oval(ctx, x - size * .065, y + size * .10, size * .025, size * .021, ink);
        oval(ctx, x - size * .10, y + size * .145, size * .014, size * .012, ink);
        glyph(ctx, spec.text ?? spec.glyphs?.[0] ?? "…", x, y, size * .095, "#8174A8");
    });

    registerFx("prop", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "hand");
        const id = spec.id ?? spec.prop;
        const bob = env.reducedMotion ? 0 : Math.sin(t * 3) * size * .013;
        const detail = id === "flower" ? { ...spec, grow: Math.min(1, Math.max(0, t / 2)) } : spec;
        props.get(id)?.(ctx, x, y + bob, size, env, detail);
    });

    function heart(ctx, x, y, r, fill, stroke) {
        ctx.beginPath();
        ctx.moveTo(x, y + r * .91);
        ctx.bezierCurveTo(x - r * 2, y - r * .45, x - r * .57, y - r * 1.24, x, y - r * .43);
        ctx.bezierCurveTo(x + r * .57, y - r * 1.24, x + r * 2, y - r * .45, x, y + r * .91);
        ctx.fillStyle = fill;
        ctx.fill();
        if (stroke) {
            ctx.strokeStyle = stroke;
            ctx.stroke();
        }
    }

    registerProp("heartBig", (ctx, x, y, scale, env, spec) => {
        ctx.lineWidth = 1.2;
        heart(ctx, x, y, scale * .13, color(spec, env, 0, PINK), "#AA6D87");
    });

    registerProp("bulb", (ctx, x, y, scale, env, spec) => {
        const r = scale * .085;
        ctx.lineWidth = 1.2;
        oval(ctx, x, y - r * .28, r, r * 1.05, color(spec, env, 0, CREAM), "#A97F4E");
        line(ctx, x - r * .39, y + r * .71, x + r * .39, y + r * .71, LAVENDER, r * .30);
        line(ctx, x - r * .24, y + r * 1.09, x + r * .24, y + r * 1.09, LAVENDER, r * .23);
    });

    function snowflake(ctx, x, y, r, ink, width) {
        for (let i = 0; i < 6; i++) {
            const angle = i * TAU / 6;
            const dx = Math.cos(angle) * r, dy = Math.sin(angle) * r;
            line(ctx, x, y, x + dx, y + dy, ink, width);
            line(ctx, x + dx * .65, y + dy * .65, x + dx * .83 - dy * .25, y + dy * .83 + dx * .25, ink, width);
            line(ctx, x + dx * .65, y + dy * .65, x + dx * .83 + dy * .25, y + dy * .83 - dx * .25, ink, width);
        }
    }

    // Draw each small prop in local coordinates, with a one-pixel outline.
    function smallProp(id, draw) {
        registerProp(id, (ctx, x, y, size, env, spec) => {
            const r = size * .075;
            if (r === 0) return;
            ctx.translate(x, y);
            ctx.scale(r, r);
            ctx.lineWidth = 1.2 / r;
            ctx.lineJoin = "round";
            draw(ctx, env, spec, ctx.lineWidth);
        });
    }

    function box(ctx, x, y, w, h, radius, fill, stroke) {
        ctx.beginPath();
        if (ctx.roundRect) ctx.roundRect(x, y, w, h, radius);
        else ctx.rect(x, y, w, h);
        paintShape(ctx, fill, stroke);
    }

    function polygon(ctx, points, fill, stroke) {
        ctx.beginPath();
        ctx.moveTo(...points[0]);
        for (const point of points.slice(1)) ctx.lineTo(...point);
        ctx.closePath();
        paintShape(ctx, fill, stroke);
    }

    function paintShape(ctx, fill, stroke) {
        ctx.fillStyle = fill;
        ctx.fill();
        ctx.strokeStyle = stroke;
        ctx.stroke();
    }

    const PLUM = "#8174A8";
    const NAVY = "#607F99";
    const GOLD_INK = "#A97F4E";
    const ROSE = "#AA6D87";
    const GREEN = "#6C9A82";
    const MINT = "#B9E6D3";

    smallProp("laptop", (ctx, env, spec, w) => {
        box(ctx, -.92, -.74, 1.84, 1.23, .16, BLUE, NAVY);
        box(ctx, -1.10, .46, 2.20, .24, .10, LAVENDER, NAVY);
        line(ctx, -.56, -.4, .21, -.4, WHITE, w);
        line(ctx, -.56, -.12, .49, -.12, WHITE, w);
    });

    smallProp("magnifier", (ctx, env, spec, w) => {
        line(ctx, .20, .20, .86, .88, PLUM, w * 2.5);
        oval(ctx, -.25, -.25, .62, .62, BLUE, PLUM);
        line(ctx, -.55, -.42, -.37, -.58, WHITE, w);
    });

    smallProp("bug", (ctx, env, spec, w) => {
        for (const y of [-.38, 0, .38]) line(ctx, -.82, y, .82, y, GREEN, w);
        oval(ctx, 0, -.59, .35, .36, BLUE, GREEN);
        oval(ctx, 0, .13, .62, .67, MINT, GREEN);
        line(ctx, 0, -.43, 0, .73, GREEN, w);
    });

    smallProp("barChart", (ctx) => {
        box(ctx, -.94, -.91, 1.88, 1.82, .12, WHITE, NAVY);
        box(ctx, -.65, .20, .27, .42, .04, PINK, ROSE);
        box(ctx, -.14, -.10, .27, .72, .04, LAVENDER, PLUM);
        box(ctx, .37, -.55, .27, 1.17, .04, MINT, GREEN);
    });

    smallProp("envelope", (ctx) => {
        box(ctx, -.97, -.64, 1.94, 1.28, .13, WHITE, PLUM);
        polygon(ctx, [[-.91, -.55], [.91, -.55], [0, .20]], LAVENDER, PLUM);
        oval(ctx, 0, .13, .19, .16, PINK, ROSE);
    });

    smallProp("moon", (ctx) => {
        ctx.beginPath();
        ctx.moveTo(.33, -.88);
        ctx.bezierCurveTo(-1.2, -.95, -1.23, 1.13, .37, .86);
        ctx.quadraticCurveTo(.78, .80, .89, .37);
        ctx.quadraticCurveTo(-.26, .52, .33, -.88);
        ctx.closePath();
        paintShape(ctx, CREAM, GOLD_INK);
    });

    smallProp("coin", (ctx, env, spec, w) => {
        oval(ctx, 0, 0, .68, .88, CREAM, GOLD_INK);
        oval(ctx, 0, 0, .41, .61, "#FFD78C", GOLD_INK);
        line(ctx, 0, -.22, 0, .22, GOLD_INK, w);
    });

    smallProp("clock", (ctx, env, spec, w) => {
        const angle = env.t * 2 - Math.PI / 2;
        oval(ctx, 0, 0, .89, .89, WHITE, PLUM);
        line(ctx, 0, 0, -.31, .11, PLUM, w);
        line(ctx, 0, 0, Math.cos(angle) * .56, Math.sin(angle) * .56, PLUM, w);
    });

    smallProp("flame", (ctx) => {
        ctx.beginPath();
        ctx.moveTo(.07, -1);
        ctx.bezierCurveTo(.2, -.37, .93, -.28, .72, .41);
        ctx.bezierCurveTo(.44, 1.14, -.69, 1, -.73, .32);
        ctx.quadraticCurveTo(-.79, -.12, -.38, -.46);
        ctx.quadraticCurveTo(-.38, -.05, .07, -1);
        paintShape(ctx, "#FFC49E", "#BA7857");
        oval(ctx, .02, .38, .32, .38, CREAM);
    });

    smallProp("topHat", (ctx) => {
        box(ctx, -.66, -.93, 1.32, 1.45, .16, LAVENDER, PLUM);
        box(ctx, -.66, .19, 1.32, .32, .06, PINK, PLUM);
        box(ctx, -1, .46, 2, .3, .13, LAVENDER, PLUM);
    });

    smallProp("rabbit", (ctx) => {
        for (const x of [-.29, .29]) oval(ctx, x, -.62, .23, .5, WHITE, ROSE);
        for (const x of [-.29, .29]) oval(ctx, x, -.64, .09, .31, PINK);
        oval(ctx, 0, .10, .67, .55, WHITE, ROSE);
        for (const x of [-.25, .25]) oval(ctx, x, .08, .06, .07, ROSE);
        oval(ctx, 0, .26, .10, .06, PINK);
    });

    smallProp("cards", (ctx) => {
        ctx.rotate(-.23);
        box(ctx, -.98, -.82, 1.12, 1.64, .12, LAVENDER, PLUM);
        ctx.rotate(.46);
        box(ctx, -.18, -.84, 1.12, 1.64, .12, WHITE, PLUM);
        heart(ctx, .38, -.03, .24, PINK);
    });

    smallProp("prism", (ctx) => {
        polygon(ctx, [[-.95, .65], [-.12, -.94], [.38, -.76], [.94, .52], [.60, .66]], LAVENDER, PLUM);
        polygon(ctx, [[-.95, .65], [-.12, -.94], [.60, .66]], BLUE, PLUM);
    });

    smallProp("comet", (ctx) => {
        polygon(ctx, [[-1.35, -.31], [.37, -.57], [.49, .51]], PINK, ROSE);
        polygon(ctx, [[-1.14, .45], [.30, -.27], [.52, .50]], LAVENDER, PLUM);
        oval(ctx, .5, -.04, .54, .53, CREAM, GOLD_INK);
    });

    smallProp("paw", (ctx) => {
        for (const x of [-.66, -.23, .23, .66]) oval(ctx, x, -.51 + .34 * Math.abs(x), .18, .24, PINK, ROSE);
        oval(ctx, 0, .35, .59, .45, PINK, ROSE);
    });

    smallProp("rainbow", (ctx) => {
        const colors = [PINK, CREAM, MINT, BLUE, LAVENDER];
        for (const [i, color] of colors.entries()) {
            ctx.beginPath();
            ctx.arc(0, .39, .94 - i * .14, Math.PI, TAU);
            ctx.strokeStyle = color;
            ctx.lineWidth = .16;
            ctx.stroke();
        }
    });

    smallProp("quill", (ctx, env, spec, w) => {
        ctx.rotate(.43);
        oval(ctx, 0, -.36, .36, .66, LAVENDER, PLUM);
        line(ctx, 0, -.70, 0, .98, PLUM, w);
        line(ctx, 0, -.10, .24, -.36, PLUM, w);
    });

    smallProp("paper", (ctx, env, spec, w) => {
        box(ctx, -.67, -.92, 1.34, 1.84, .10, WHITE, PLUM);
        for (const y of [-.42, -.12, .18]) line(ctx, -.36, y, .36, y, LAVENDER, w);
    });

    smallProp("wateringCan", (ctx) => {
        oval(ctx, -.64, -.09, .34, .41, WHITE, GREEN);
        polygon(ctx, [[.40, .24], [.91, -.40], [1.14, -.30], [.67, .55]], MINT, GREEN);
        box(ctx, -.52, -.38, 1.12, 1.03, .20, MINT, GREEN);
        oval(ctx, .04, -.40, .41, .13, BLUE, GREEN);
    });

    smallProp("flower", (ctx, env, spec, w) => {
        const top = -.12 - .74 * spec.grow;
        line(ctx, 0, .25, 0, top, GREEN, w * 1.3);
        oval(ctx, .23, .09, .24, .12, MINT, GREEN);
        const bloom = .18 + .15 * spec.grow;
        for (let i = 0; i < 5; i++) {
            const angle = i * TAU / 5;
            oval(ctx, Math.cos(angle) * bloom, top + Math.sin(angle) * bloom, .19, .19, PINK, ROSE);
        }
        oval(ctx, 0, top, .19, .19, CREAM, GOLD_INK);
        polygon(ctx, [[-.53, .27], [.53, .27], [.36, .85], [-.36, .85]], "#F1C1AD", ROSE);
    });

    smallProp("yarn", (ctx, env, spec, w) => {
        oval(ctx, 0, 0, .79, .76, PINK, ROSE);
        for (const x of [-.37, 0, .37]) line(ctx, x - .20, .38, x + .20, -.41, ROSE, w);
        line(ctx, .42, .55, 1.05, .67, ROSE, w);
    });

    smallProp("cookie", (ctx) => {
        oval(ctx, 0, 0, .84, .84, "#F5D1A0", GOLD_INK);
        for (const [x, y] of [[-.37, -.30], [.25, -.37], [0, .08], [.42, .31], [-.29, .42]]) {
            oval(ctx, x, y, .10, .10, GOLD_INK);
        }
    });

    smallProp("headphones", (ctx) => {
        ctx.beginPath();
        ctx.arc(0, .12, .73, Math.PI, TAU);
        ctx.strokeStyle = PLUM;
        ctx.stroke();
        box(ctx, -.88, .04, .45, .69, .15, LAVENDER, PLUM);
        box(ctx, .43, .04, .45, .69, .15, LAVENDER, PLUM);
    });

    smallProp("umbrella", (ctx, env, spec, w) => {
        line(ctx, 0, -.93, 0, .75, PLUM, w);
        line(ctx, 0, .75, -.26, .75, PLUM, w);
        ctx.beginPath();
        ctx.arc(0, .0, .95, Math.PI, TAU);
        ctx.closePath();
        paintShape(ctx, LAVENDER, PLUM);
    });

    smallProp("giftBox", (ctx) => {
        oval(ctx, -.30, -.64, .29, .19, PINK, ROSE);
        oval(ctx, .30, -.64, .29, .19, PINK, ROSE);
        box(ctx, -.77, -.48, 1.54, 1.27, .10, LAVENDER, PLUM);
        box(ctx, -.9, -.52, 1.8, .38, .10, LAVENDER, PLUM);
        box(ctx, -.16, -.52, .32, 1.31, .04, PINK, ROSE);
    });

    smallProp("pillow", (ctx, env, spec, w) => {
        box(ctx, -1.03, -.59, 2.06, 1.18, .38, WHITE, PLUM);
        line(ctx, -.69, -.29, -.50, -.15, LAVENDER, w);
        line(ctx, .69, .29, .50, .15, LAVENDER, w);
    });

    smallProp("pompom", (ctx, env, spec, w) => {
        ctx.rotate(Math.sin(env.t * 6) * .21);
        for (let i = 0; i < 10; i++) {
            const angle = i * TAU / 10;
            oval(ctx, Math.cos(angle) * .49, Math.sin(angle) * .49, .29, .29, i % 2 ? PINK : CREAM, ROSE);
        }
        oval(ctx, 0, 0, .48, .48, PINK, ROSE);
        line(ctx, .05, .54, .16, .95, ROSE, w * 1.5);
    });

    smallProp("mic", (ctx, env, spec, w) => {
        ctx.rotate(.36);
        box(ctx, -.21, -.12, .42, 1.04, .14, LAVENDER, PLUM);
        oval(ctx, 0, -.45, .47, .47, PINK, ROSE);
        line(ctx, -.3, -.46, .3, -.46, ROSE, w);
        line(ctx, -.22, -.65, .22, -.65, ROSE, w);
    });

    smallProp("snowflake", (ctx, env, spec, w) => {
        ctx.rotate(env.t * .3);
        snowflake(ctx, 0, 0, .87, NAVY, w);
        oval(ctx, 0, 0, .16, .16, BLUE, NAVY);
    });

    smallProp("donut", (ctx) => {
        oval(ctx, 0, 0, .89, .82, "#F5D1A0", GOLD_INK);
        oval(ctx, 0, -.09, .79, .66, PINK, ROSE);
        oval(ctx, 0, -.07, .25, .21, CREAM, ROSE);
        for (const [x, y] of [[-.49, -.25], [.38, -.36], [.37, .23], [-.32, .30]]) oval(ctx, x, y, .09, .04, WHITE);
    });

    smallProp("cup", (ctx) => {
        polygon(ctx, [[-.61, -.79], [.61, -.79], [.43, .79], [-.43, .79]], WHITE, NAVY);
        polygon(ctx, [[-.54, -.23], [.54, -.23], [.43, .74], [-.43, .74]], BLUE, NAVY);
        oval(ctx, 0, -.79, .61, .12, WHITE, NAVY);
    });

    smallProp("clawd", (ctx, env) => {
        ctx.translate(0, -Math.abs(Math.sin(env.t * 3.4)) * .43);
        ctx.rotate(Math.sin(env.t * 5.2) * .05);
        const copper = "#F2AB85", ink = "#A26043";
        for (const x of [-.96, .69]) box(ctx, x, -.12, .27, .31, .04, copper, ink);
        for (const x of [-.57, -.25, .12, .44]) box(ctx, x, .38, .20, .26, .03, copper, ink);
        box(ctx, -.79, -.48, 1.58, .94, .19, copper, ink);
        for (const x of [-.29, .29]) oval(ctx, x, -.05, .09, .12, "#684435");
        for (const x of [-.49, .49]) oval(ctx, x, .14, .12, .07, PINK);
    });

    const api = { registerFx, registerProp, hasFx, hasProp, listFx, listProps, drawFx, drawFxList, anchorPoint, MAX_PARTICLES };
    if (typeof window !== "undefined") window.DeskPetFx = api;
    if (typeof module !== "undefined") module.exports = api;
})();
