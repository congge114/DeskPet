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
    const faces = new Map();
    const accessories = new Map();
    const TOY_KINDS = Object.freeze(["coffee_bean", "banana", "yarn_ball", "star_ball"]);
    const registerFx = (type, fn) => fx.set(type, fn);
    const registerProp = (id, fn) => props.set(id, fn);
    const registerFace = (id, fn) => faces.set(id, fn);
    const registerAccessory = (id, fn) => accessories.set(id, fn);
    const hasFx = (type) => fx.has(type);
    const hasProp = (id) => props.has(id);
    const hasFace = (id) => faces.has(id);
    const hasAccessory = (id) => accessories.has(id);
    const listFx = () => [...fx.keys()].sort();
    const listProps = () => [...props.keys()].sort();
    const listFaces = () => [...faces.keys()].sort();
    const listAccessories = () => [...accessories.keys()].sort();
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

    function drawFace(ctx, spec, env) {
        try {
            const options = typeof spec === "string" ? { id: spec } : spec;
            const drawer = faces.get(options?.id);
            if (!drawer || !env.face) return;
            const frame = env.reducedMotion ? { ...env, t: 0, time: 0 } : env;
            ctx.save();
            try {
                ctx.globalAlpha = (ctx.globalAlpha ?? 1) * frame.fade;
                drawer(ctx, options, frame);
            } finally {
                ctx.restore();
            }
        } catch {
            // A malformed face overlay must not interrupt rendering.
        }
    }

    function drawAccessory(ctx, id, env) {
        try {
            const drawer = accessories.get(id);
            if (!drawer || !env?.face) return;
            const frame = env.reducedMotion ? { ...env, t: 0, time: 0 } : env;
            ctx.save();
            try {
                ctx.globalAlpha = (ctx.globalAlpha ?? 1) * (frame.fade ?? 1);
                drawer(ctx, frame);
            } finally {
                ctx.restore();
            }
        } catch {
            // A malformed accessory must not interrupt rendering.
        }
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

    function atFace(ctx, face, point, draw) {
        const span = Math.max(8, face.eyeSpan);
        ctx.save();
        try {
            ctx.translate(point.x, point.y);
            ctx.rotate(face.angle ?? 0);
            ctx.scale(span * (face.flipSign ?? 1), span);
            draw();
        } finally {
            ctx.restore();
        }
    }

    function sparkle(ctx, x, y, r, ink, angle = 0, stroke) {
        const points = Array.from({ length: 8 }, (_, i) => {
            const a = angle + i * TAU / 8;
            const length = r * (i % 2 ? .27 : 1);
            return [x + Math.cos(a) * length, y + Math.sin(a) * length];
        });
        polygon(ctx, points, ink, stroke);
    }

    function glow(ctx, x, y, rx, ry, inner, outer) {
        if (rx <= 0 || ry <= 0) return;
        ctx.save();
        try {
            ctx.translate(x, y);
            ctx.scale(rx, ry);
            const gradient = ctx.createRadialGradient(0, 0, 0, 0, 0, 1);
            gradient.addColorStop(0, inner);
            gradient.addColorStop(1, outer);
            oval(ctx, 0, 0, 1, 1, gradient);
        } finally {
            ctx.restore();
        }
    }

    function cheeks(ctx, face, ink, decorate) {
        for (const [i, cheek] of [face.leftCheek, face.rightCheek].entries()) {
            const side = i ? 1 : -1;
            atFace(ctx, face, cheek, () => {
                glow(ctx, side * .07, .045, .21, .11, ink, ink.slice(0, 7) + "00");
                decorate?.(side);
            });
        }
    }

    function crescent(ctx, x, y, r, ink) {
        ctx.beginPath();
        ctx.moveTo(x + r * .13, y - r);
        ctx.bezierCurveTo(x - r * 1.12, y - r * .91, x - r * 1.12, y + r * 1.14, x + r * .24, y + r * .73);
        ctx.quadraticCurveTo(x + r * .61, y + r * .61, x + r * .83, y + r * .24);
        ctx.quadraticCurveTo(x - r * .26, y + r * .53, x + r * .13, y - r);
        ctx.fillStyle = ink;
        ctx.fill();
    }

    function strokePath(ctx, ink, width) {
        ctx.strokeStyle = ink;
        ctx.lineWidth = width;
        ctx.lineCap = "round";
        ctx.lineJoin = "round";
        ctx.stroke();
    }

    function droplet(ctx, x, y, r, ink) {
        ctx.beginPath();
        ctx.moveTo(x, y - r);
        ctx.bezierCurveTo(x + r * .28, y - r * .3, x + r, y + r * .08, x + r * .7, y + r * .57);
        ctx.quadraticCurveTo(x, y + r * 1.25, x - r * .7, y + r * .57);
        ctx.bezierCurveTo(x - r, y + r * .08, x - r * .28, y - r * .3, x, y - r);
        ctx.fillStyle = ink;
        ctx.fill();
        oval(ctx, x - r * .24, y + r * .23, r * .15, r * .24, "#FFFFFFCC");
    }

    registerFace("sparkle_blush", (ctx, _spec, { face }) => {
        cheeks(ctx, face, "#FF9EBB66", (side) => {
            ctx.lineWidth = .014;
            sparkle(ctx, side * .26, .025, .048, WHITE, 0, "#FFD5E1D9");
        });
    });

    registerFace("sleep_eyes", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.rightCheek, () => {
            const r = .13 + .04 * Math.sin(t * 1.8);
            const y = .13 - .06 * Math.sin(t * 1.8);
            glow(ctx, .45, y, r * 1.3, r * 1.45, "#E2F5FFA8", "#BFE4FA00");
            ctx.lineWidth = .018;
            oval(ctx, .45, y, r, r * 1.16, "#BFE4FA59", "#B2DFF4CE");
            oval(ctx, .45 - r * .34, y - r * .47, r * .22, r * .15, WHITE);
        });
        atFace(ctx, face, face.headTop, () => {
            const sway = .06 * Math.sin(t * 2);
            line(ctx, .43, -.58, .43 + sway, -.33, "#F6DE9AAA", .018);
            crescent(ctx, .43 + sway, -.27, .095, CREAM);
            sparkle(ctx, .60, -.56, .055, WHITE);
        });
    });

    registerFace("spiral_eyes", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.lineWidth = .016;
            oval(ctx, 0, -.38, .64, .19, null, "#F8DEA376");
            for (let i = 0; i < 3; i++) {
                const a = t * 2.6 + i * TAU / 3;
                sparkle(ctx, Math.cos(a) * .64, -.38 + Math.sin(a) * .19,
                    .095 + .025 * Math.sin(a), "#FFD27D", a);
            }
            for (const side of [-1, 1]) {
                ctx.beginPath();
                ctx.moveTo(side * .82, -.35);
                for (let i = 1; i <= 16; i++) {
                    const a = t * 2 + i * TAU / 11;
                    const r = i * .0055;
                    ctx.lineTo(side * .82 + r * Math.cos(a), -.35 + r * Math.sin(a));
                }
                strokePath(ctx, "#C8ADE9", .023);
            }
        });
    });

    registerFace("heart_eyes", (ctx, _spec, { face, t }) => {
        cheeks(ctx, face, "#FFD2AF79");
        atFace(ctx, face, face.center ?? face.forehead, () => {
            for (const side of [-1, 1]) {
                const y = -.22 + .09 * Math.sin(t * 3.6 + side);
                heart(ctx, side * .95, y, .16, "#F699BE");
                heart(ctx, side * .95, y - .019, .102, "#FFC7DA");
                oval(ctx, side * .95 - .051, y - .053, .033, .019, WHITE);
            }
        });
    });

    registerFace("star_eyes", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.forehead, () => {
            for (const side of [-1, 1]) {
                const y = -.12 + .055 * Math.sin(t * 3 + side);
                const r = .145 + .035 * Math.sin(t * 4 + side);
                sparkle(ctx, side * .92, y, r, "#FFD27D", .15 * side);
                sparkle(ctx, side * .92, y, r * .48, WHITE, .15 * side);
                sparkle(ctx, side * 1.10, y - .16, .045, CREAM);
            }
        });
    });

    registerFace("angry_brow", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.forehead, () => {
            ctx.translate(.68, -.18);
            const r = .105 + .019 * Math.sin(t * 5);
            ctx.beginPath();
            for (const x of [-1, 1]) {
                for (const y of [-1, 1]) {
                    ctx.moveTo(x * r, y * r * .32);
                    ctx.quadraticCurveTo(x * r * .22, y * r * .22, x * r * .32, y * r);
                }
            }
            strokePath(ctx, "#E2556A", .039);
            const phase = unit(t * .85);
            const y = -.21 - phase * .22;
            glow(ctx, .19, y, .14, .09, "#FFF4F4DD", "#F7B9D000");
            glow(ctx, .25, y - .045, .085, .07, "#FFF7EBC8", "#FFF7EB00");
        });
    });

    registerFace("tears", (ctx, _spec, { face, t }) => {
        for (const [i, cheek] of [face.leftCheek, face.rightCheek].entries()) {
            const side = i ? 1 : -1;
            atFace(ctx, face, cheek, () => {
                const phase = unit(t * 1.2 + i * .5);
                droplet(ctx, side * (.14 + phase * .08), .12 + phase * .37, .080, "#90CBEFC9");
                sparkle(ctx, side * .24, .06, .043, "#E6F9FFE5");
            });
        }
    });

    registerFace("sweat_face", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.forehead, () => {
            for (let i = 0; i < 3; i++) {
                const x = .64 + i * .075;
                line(ctx, x, -.56, x, -.32 + i * .034, "#C9B7E9AF", .025);
            }
            droplet(ctx, .88, -.11 + unit(t * .76) * .31, .13, "#7CC7F5");
        });
    });

    registerFace("sunglasses", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(0, -.20);
            ctx.rotate(-.12);
            line(ctx, -.18, -.043, .18, -.043, "#766690", .056);
            ctx.lineWidth = .025;
            for (const x of [-.35, .35]) {
                oval(ctx, x, 0, .215, .135, "#6D6895", "#D4C7EA");
                const sweep = (unit(t * .7 + .16) - .5) * .25;
                line(ctx, x + sweep - .035, .061, x + sweep + .045, -.064, "#FFFFFFC0", .025);
                sparkle(ctx, x + .13, -.08, .050, "#CDEEFF");
            }
        });
    });

    registerFace("glasses_glint", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.forehead, () => {
            const phase = unit(t * .8);
            const x = .82 + phase * .14, y = .27 - phase * .23;
            const r = .058 + .105 * Math.sin(Math.PI * phase);
            sparkle(ctx, x, y, r, "#B9EDFC", -.49);
            sparkle(ctx, x, y, r * .63, WHITE, -.49);
            ctx.beginPath();
            ctx.moveTo(1.02, .19);
            ctx.lineTo(1.13, .19);
            ctx.lineTo(1.13, -.055);
            ctx.lineTo(1.02, -.055);
            strokePath(ctx, "#9BD8E9AA", .022);
        });
    });

    registerFace("fever_patch", (ctx, _spec, { face, t }) => {
        cheeks(ctx, face, "#F89CAB82");
        atFace(ctx, face, face.forehead, () => {
            ctx.translate(.85, -.038);
            ctx.rotate(.28);
            ctx.lineWidth = .023;
            box(ctx, -.075, -.27, .15, .40, .075, "#F5FBFF", "#A0C8DB");
            const mercury = .14 + .058 * Math.sin(t * 2.4);
            line(ctx, 0, .075, 0, .075 - mercury, "#E97F99", .047);
            oval(ctx, 0, .13, .093, .085, "#F49AB8", "#C87895");
            for (const y of [-.16, -.088]) line(ctx, .033, y, .061, y, "#A0C8DB", .015);
        });
    });

    registerFace("shock_face", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            const pulse = .04 * Math.sin(t * 9);
            for (const [x, y, angle, ink] of [
                [-.68, -.17, -.60, "#FFE078"], [.02, -.47, .08, "#7AD8F5"], [.69, -.13, .59, "#FFE078"],
            ]) {
                const tipX = x + Math.sin(angle) * .22;
                const tipY = y - .21 + pulse;
                polygon(ctx, [[x - .03, y - .025], [tipX - .047, tipY], [tipX + .031, tipY - .016],
                    [x + .034, y - .045]], ink);
                oval(ctx, x, y + .047, .032, .035, ink);
            }
        });
    });

    registerFace("smug_grin", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.forehead, () => {
            sparkle(ctx, .91, .10, .108 + .022 * Math.sin(t * 3.4), "#FFD27D", -.23);
            const y = -.20 - .095 * Math.sin(t * 2.8);
            line(ctx, 1.05, y + .03, 1.05, y - .12, "#C4A9E7", .026);
            line(ctx, 1.05, y - .12, 1.13, y - .08, "#C4A9E7", .023);
            oval(ctx, 1.02, y + .04, .047, .029, "#C4A9E7");
            sparkle(ctx, .8, y - .047, .036, WHITE);
        });
    });

    registerFace("headphones", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.beginPath();
            ctx.moveTo(-1.05, .57);
            ctx.bezierCurveTo(-1.12, -.79, 1.12, -.79, 1.05, .57);
            strokePath(ctx, "#B6A1D3", .076);
            strokePath(ctx, "#F4E7FF", .036);
            for (const x of [-1.05, 1.05]) {
                const light = .105 + .017 * Math.sin(t * 2.6);
                ctx.lineWidth = .028;
                oval(ctx, x, .57, .15, .235, LAVENDER, "#AA94C8");
                oval(ctx, x, .57, light, light * 1.34, "#C3F0F3");
                oval(ctx, x - .024, .49, .052, .025, WHITE);
            }
        });
    });

    registerFace("crown", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(0, -.28 + .04 * Math.sin(t * 2.6));
            ctx.lineWidth = .027;
            ctx.lineJoin = "round";
            polygon(ctx, [[-.42, -.32], [-.21, -.18], [0, -.48], [.21, -.18],
                [.42, -.32], [.32, .047], [-.32, .047]], "#FFD78C", "#C99F5F");
            line(ctx, -.26, -.017, .26, -.017, "#FFF1BA", .034);
            for (const [i, ink] of [PINK, BLUE, MINT].entries()) {
                oval(ctx, (i - 1) * .18, -.096, .043, .045, ink);
            }
            sparkle(ctx, .28, -.47, .095, CREAM);
        });
    });

    registerFace("mask_sleep", (ctx, _spec, { face, t }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(.32, -.27 + Math.sin(t * 1.9) * .035);
            glow(ctx, 0, -.10, .40, .31, "#DDCFF49C", "#DDCFF400");
            crescent(ctx, -.025, -.09, .225, "#D7BFF2");
            crescent(ctx, -.055, -.12, .165, "#F2E8FF");
            sparkle(ctx, .23, -.22, .077, CREAM);
            sparkle(ctx, .36, -.12, .045, WHITE);
            sparkle(ctx, -.28, -.31, .045, WHITE);
        });
    });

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
        const { x, size, t } = geometry({ ...spec, anchor: "side", dx: spec.dx ?? .22 }, env, "side");
        const y = env.starY + size * (spec.dy ?? .015);
        const count = Math.min(2, spec.count ?? 2);
        for (let i = 0; i < count; i++) {
            const phase = unit(t * 1.05 + i * .53);
            droplet(ctx, x - i * size * .048, y + phase * size * .14,
                size * (.032 - i * .009), "#7CC7F5");
        }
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
        const { x, y, size, t } = geometry({ ...spec, scale: spec.scale ?? 1.25 }, env, "hand");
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
        if (fill) {
            ctx.fillStyle = fill;
            ctx.fill();
        }
        if (stroke) {
            ctx.strokeStyle = stroke;
            ctx.stroke();
        }
    }

    const PLUM = "#8174A8";
    const NAVY = "#607F99";
    const GOLD_INK = "#A97F4E";
    const ROSE = "#AA6D87";
    const GREEN = "#6C9A82";
    const MINT = "#B9E6D3";

    registerAccessory("sprout", (ctx, { face, t = 0 }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(0, -.12 + .045 * Math.sin(t * 3));
            line(ctx, 0, .025, 0, -.31, GREEN, .043);
            ctx.lineWidth = .025;
            for (const side of [-1, 1]) {
                ctx.save();
                try {
                    ctx.translate(side * .16, -.34);
                    ctx.rotate(-side * .58);
                    oval(ctx, 0, 0, .187, .09, MINT, GREEN);
                    line(ctx, -side * .07, 0, side * .09, 0, "#E5F8E8", .024);
                } finally {
                    ctx.restore();
                }
            }
        });
    });

    registerAccessory("bow", (ctx, { face }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(-.61, -.12);
            ctx.rotate(-.26);
            ctx.lineWidth = .025;
            ctx.lineJoin = "round";
            for (const side of [-1, 1]) {
                polygon(ctx, [[0, 0], [side * .27, -.18], [side * .32, .13],
                    [side * .20, .15]], PINK, ROSE);
                line(ctx, side * .09, -.015, side * .22, -.06, "#FFE5EF", .032);
            }
            oval(ctx, 0, 0, .09, .105, "#FFD9E7", ROSE);
        });
    });

    for (const id of ["headphones", "crown", "sunglasses"]) {
        const draw = faces.get(id);
        registerAccessory(id, (ctx, env) => draw(ctx, { id }, env));
    }

    registerAccessory("halo", (ctx, { face, t = 0 }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(0, -.36 + .05 * Math.sin(t * 2.4));
            ctx.rotate(-.18);
            ctx.lineWidth = .14;
            oval(ctx, 0, 0, .48, .125, null, "#FFE39966");
            ctx.lineWidth = .059;
            oval(ctx, 0, 0, .48, .125, null, "#F2C777");
            ctx.lineWidth = .027;
            oval(ctx, 0, -.014, .48, .125, null, CREAM);
        });
    });

    registerAccessory("scarf", (ctx, { face, mouth = face.mouth, t = 0 }) => {
        atFace(ctx, face, mouth, () => {
            ctx.translate(0, .58);
            const flutter = .11 * Math.sin(t * 4);
            ctx.lineWidth = .028;
            ctx.lineJoin = "round";
            polygon(ctx, [[.52, .03], [.76, .03], [.84 + flutter, .37],
                [.61 + flutter, .33]], "#F6C9AB", ROSE);
            line(ctx, .59 + flutter * .75, .24, .81 + flutter * .75, .27, CREAM, .045);
            box(ctx, -.69, -.025, 1.45, .20, .09, "#F6C9AB", ROSE);
            for (const x of [-.43, -.15, .13, .41]) {
                line(ctx, x, .011, x + .075, .138, CREAM, .049);
            }
        });
    });

    registerAccessory("moon_charm", (ctx, { face, t = 0 }) => {
        atFace(ctx, face, face.headTop, () => {
            ctx.translate(.65, -.18);
            const swing = .06 * Math.sin(t * 3.4);
            line(ctx, -.09, -.02, .24, -.12, PLUM, .045);
            crescent(ctx, 0, -.04, .225, PLUM);
            crescent(ctx, .01, -.045, .175, LAVENDER);
            line(ctx, .16, -.025, .16 + swing, .19, PLUM, .026);
            ctx.lineWidth = .022;
            sparkle(ctx, .16 + swing, .22, .103, CREAM, 0, PLUM);
        });
    });

    function drawToy(ctx, kind, x, y, size, angle, env = {}) {
        if (!TOY_KINDS.includes(kind) || !(size > 0)) return;
        try {
            ctx.save();
            try {
                ctx.globalAlpha = (ctx.globalAlpha ?? 1) * (env.fade ?? 1);
                ctx.translate(x, y);
                ctx.rotate(env.reducedMotion ? 0 : angle);
                ctx.scale(size, size);
                ctx.lineWidth = .042;
                ctx.lineJoin = "round";

                if (kind === "coffee_bean") {
                    oval(ctx, 0, 0, .29, .45, "#D6A68E", "#976852");
                    ctx.beginPath();
                    ctx.moveTo(-.02, -.39);
                    ctx.bezierCurveTo(.28, -.13, -.27, .13, .03, .39);
                    strokePath(ctx, "#976852", .055);
                    oval(ctx, -.13, -.17, .052, .099, "#F4D1B8");
                } else if (kind === "banana") {
                    ctx.beginPath();
                    ctx.moveTo(-.43, -.17);
                    ctx.bezierCurveTo(-.13, .16, .29, .12, .37, -.29);
                    ctx.lineTo(.47, -.25);
                    ctx.bezierCurveTo(.48, .28, .02, .52, -.38, .12);
                    ctx.closePath();
                    paintShape(ctx, "#FFE494", GOLD_INK);
                    line(ctx, .39, -.27, .42, -.32, GOLD_INK, .066);
                    ctx.beginPath();
                    ctx.moveTo(-.28, .045);
                    ctx.quadraticCurveTo(.04, .36, .36, .035);
                    strokePath(ctx, "#FFF7CD", .045);
                } else if (kind === "yarn_ball") {
                    oval(ctx, -.04, 0, .38, .38, PINK, ROSE);
                    for (const offset of [-.13, 0, .13]) {
                        ctx.beginPath();
                        ctx.moveTo(offset - .19, .19);
                        ctx.quadraticCurveTo(offset - .045, -.14, offset + .16, -.23);
                        strokePath(ctx, ROSE, .041);
                    }
                    ctx.beginPath();
                    ctx.moveTo(.16, .32);
                    ctx.quadraticCurveTo(.36, .53, .46, .29);
                    strokePath(ctx, ROSE, .041);
                } else {
                    oval(ctx, 0, 0, .41, .41, BLUE, NAVY);
                    const points = Array.from({ length: 10 }, (_, i) => {
                        const a = i * TAU / 10 - Math.PI / 2;
                        const r = i % 2 ? .125 : .255;
                        return [r * Math.cos(a), r * Math.sin(a)];
                    });
                    polygon(ctx, points, CREAM, GOLD_INK);
                    oval(ctx, -.23, -.24, .066, .034, WHITE);
                }
            } finally {
                ctx.restore();
            }
        } catch {
            // A malformed toy must not interrupt rendering.
        }
    }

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

    smallProp("fan", (ctx, env, _spec, w) => {
        ctx.translate(-.65, .38);
        ctx.rotate(-.32 + Math.sin(env.t * 7) * .39);
        line(ctx, 0, .28, 0, 1.04, "#B78B60", w * 2);
        oval(ctx, 0, -.22, .72, .65, "#FFF0C1", "#CAA26B");
        oval(ctx, 0, -.24, .60, .52, "#FBD0DE");
        for (const x of [-.39, 0, .39]) line(ctx, 0, .35, x, -.57, "#FFFFFFA8", w * .72);
        sparkle(ctx, .21, -.30, .16, WHITE);
    });

    smallProp("popsicle", (ctx, _env, _spec, w) => {
        ctx.translate(.31, -.24);
        ctx.rotate(.20);
        line(ctx, 0, .33, 0, .98, "#D1A675", w * 2.2);
        box(ctx, -.47, -.95, .94, 1.45, .29, "#F6ABBC", "#C67F9F");
        box(ctx, -.41, .18, .82, .29, .13, "#B4E3CB");
        line(ctx, -.25, -.68, -.25, -.25, "#FFF6F2", w);
        for (const [x, y] of [[.09, -.51], [.25, -.22], [-.11, -.04]]) oval(ctx, x, y, .039, .07, "#A46A8F");
    });

    smallProp("telescope", (ctx, _env, _spec, w) => {
        for (const x of [-.61, .14, .61]) line(ctx, 0, -.12, x, .83, "#A28368", w * 1.3);
        oval(ctx, 0, -.13, .19, .19, "#FFE0A5", GOLD_INK);
        ctx.rotate(-.55);
        box(ctx, -.82, -.40, 1.45, .46, .10, "#D6C5EE", PLUM);
        box(ctx, .49, -.46, .31, .58, .09, "#F3CE91", GOLD_INK);
        oval(ctx, .80, -.17, .095, .24, "#AEE6F4", NAVY);
        line(ctx, -.56, -.30, .35, -.30, WHITE, w * .65);
    });

    smallProp("lantern", (ctx, env, _spec, w) => {
        const flicker = .08 * Math.sin(env.t * 6.2);
        glow(ctx, 0, 0, 1.22 + flicker, 1.39 + flicker, "#FFE3A0AE", "#FFE3A000");
        ctx.lineWidth = w;
        oval(ctx, 0, -.79, .24, .24, null, "#B48367");
        box(ctx, -.52, -.63, 1.04, 1.22, .21, "#FFE7AC", "#BA8D6B");
        box(ctx, -.55, .53, 1.10, .23, .09, "#E5A984", "#BA8D6B");
        for (const x of [-.28, .28]) line(ctx, x, -.52, x, .51, "#D7A679", w * .65);
        sparkle(ctx, 0, .06, .22 + flicker, "#FFF8D5");
    });

    smallProp("scarf", (ctx, env, _spec, w) => {
        ctx.rotate(.23 + Math.sin(env.t * 2.8) * .08);
        box(ctx, -.66, -.57, 1.30, .53, .23, "#D8C8EF", "#A68CBD");
        box(ctx, .10, -.32, .45, 1.05, .12, "#C4AFDE", "#A68CBD");
        for (const y of [-.12, .13, .38]) line(ctx, .16, y, .49, y + .075, "#F4E5FB", w * .68);
        for (const x of [.17, .31, .46]) line(ctx, x, .68, x, .85, "#A68CBD", w * .66);
        sparkle(ctx, -.28, -.31, .17, WHITE);
    });

    function floorHalo(ctx, x, y, rx, ry, ink) {
        glow(ctx, x, y, rx * 1.14, ry * 1.3, ink + "56", ink + "00");
        ctx.lineWidth = rx * .024;
        oval(ctx, x, y, rx, ry, null, ink + "8C");
        ctx.lineWidth = rx * .010;
        oval(ctx, x, y, rx * .84, ry * .84, null, ink + "66");
    }

    registerFx("magicCircle", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const y = env.floor - size * .09, rx = size * .45, ry = size * .15;
        floorHalo(ctx, x, y, rx, ry, color(spec, env, 0, "#B9A1DF"));
        for (const [i, phase] of [0, Math.PI].entries()) {
            const points = Array.from({ length: 3 }, (_, j) => {
                const a = t * .9 + phase + j * TAU / 3;
                return [x + Math.cos(a) * rx * .86, y + Math.sin(a) * ry * .86];
            });
            ctx.lineWidth = size * .007;
            polygon(ctx, points, null, color(spec, env, i, "#C1A4E8") + "AE");
        }
        for (let i = 0; i < 7; i++) {
            const phase = unit(t * .55 + i / 7), a = i * 2.4 + t * .35;
            sparkle(ctx, x + Math.cos(a) * rx, y + Math.sin(a) * ry - phase * size * .48,
                size * .032 * Math.sin(Math.PI * phase), color(spec, env, i, CREAM), a);
        }
    });

    registerFx("spotlight", (ctx, spec, env) => {
        const { x, y, size } = geometry(spec, env, "center");
        const top = Math.max(0, y - size * .84), floor = env.floor;
        const beam = ctx.createLinearGradient(x, top, x, floor);
        beam.addColorStop(0, "#FFE29CA8");
        beam.addColorStop(1, "#FFF0B637");
        polygon(ctx, [[x - size * .095, top], [x + size * .095, top],
            [x + size * .42, floor], [x - size * .42, floor]], beam);
        const glow = ctx.createRadialGradient(x, floor, 0, x, floor, size * .44);
        glow.addColorStop(0, "#FFF4C7D9");
        glow.addColorStop(1, "#FFE29C19");
        oval(ctx, x, floor, size * .44, size * .097, glow);
        oval(ctx, x, floor, size * .26, size * .038, "#FFF6D88C");
    });

    function cloud(ctx, x, y, r, edge, light) {
        oval(ctx, x, y + r * .11, r, r * .43, edge);
        oval(ctx, x - r * .43, y - r * .08, r * .42, r * .35, light);
        oval(ctx, x + r * .02, y - r * .21, r * .47, r * .45, light);
        oval(ctx, x + r * .49, y - r * .046, r * .39, r * .33, light);
    }

    registerFx("stormCloud", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "head");
        const top = y - size * (.225 + .018 * Math.sin(t * 2));
        for (let i = 0; i < 8; i++) {
            const phase = unit(t * 1.8 + i * .37);
            const dx = size * ((i - 3.5) * .057 - phase * .035);
            const py = top + size * (.12 + phase * .26);
            line(ctx, x + dx, py, x + dx - size * .028, py + size * .059, "#9DC7E8B8", size * .012);
        }
        if (unit(t / 2.2) < .12) {
            const bolt = [[.09, .035], [.005, .19], [.072, .182], [.02, .32], [.185, .124], [.109, .135], [.17, .035]];
            polygon(ctx, bolt.map(([dx, dy]) => [x + dx * size, top + dy * size]), "#FFD27D");
        }
        cloud(ctx, x, top, size * .275, "#788BAC", "#A9BCD1");
    });

    registerFx("heatWave", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const sx = x + size * .34, sy = env.starY - size * .10;
        glow(ctx, sx, sy, size * .33, size * .33, "#FFD86B9E", "#FFD86B00");
        for (let i = 0; i < 8; i++) {
            const a = t * .37 + i * TAU / 8;
            const inner = size * .098, outer = size * (.142 + .018 * Math.sin(t * 2 + i));
            line(ctx, sx + Math.cos(a) * inner, sy + Math.sin(a) * inner,
                sx + Math.cos(a) * outer, sy + Math.sin(a) * outer, "#FFE8A6D9", size * .016);
        }
        oval(ctx, sx, sy, size * .074, size * .074, "#FFD86B");
        glow(ctx, sx - size * .018, sy - size * .022, size * .047, size * .045, "#FFF7C8", "#FFF7C800");
        for (let i = 0; i < 8; i++) {
            const phase = unit(t * .46 + i / 8);
            const px = x + size * ((i - 3.5) * .121 + .028 * Math.sin(phase * TAU + i));
            sparkle(ctx, px, env.floor - phase * size * .56, size * .022 * Math.sin(Math.PI * phase), "#FFE79EBF");
        }
    });

    registerFx("frostAura", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const y = env.floor - size * .10, rx = size * .42, ry = size * .13;
        floorHalo(ctx, x, y, rx, ry, "#A9DCF3");
        for (let i = 0; i < 12; i++) {
            const a = i * TAU / 12 + t * .35;
            const px = x + Math.cos(a) * rx, py = y + Math.sin(a) * ry;
            const r = size * (.016 + .005 * Math.sin(a));
            polygon(ctx, [[px - r, py], [px, py - r * 1.7], [px + r, py], [px, py + r * .62]], "#C9F0FBD9");
        }
        for (let i = 0; i < 6; i++) {
            const phase = unit(t * .34 + i / 6), side = i % 2 ? 1 : -1;
            const px = x + side * size * (.30 + .10 * Math.sin(phase * Math.PI));
            const py = y - size * (.10 + .61 * phase);
            ctx.save();
            try {
                ctx.translate(px, py);
                ctx.rotate(t * .8 + i);
                snowflake(ctx, 0, 0, size * .043, "#E6F9FF", size * .006);
            } finally {
                ctx.restore();
            }
        }
    });

    registerFx("codeRain", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const tokens = ["</>", "{ }", "fn"], inks = ["#BFECE2", "#9FD9EE", "#DBF8F2"];
        for (const side of [-1, 1]) {
            for (let i = 0; i < tokens.length; i++) {
                const phase = unit(t * (.34 + i * .035) + (i + (side > 0 ? .45 : 0)) / tokens.length);
                const px = x + side * size * (.46 + .026 * Math.sin(phase * TAU));
                const py = env.floor - size * (.15 + phase * .65);
                const width = size * .144, height = size * .087;
                box(ctx, px - width / 2, py - height / 2, width, height, height * .45, inks[i] + "50");
                glyph(ctx, tokens[i], px, py, size * .056, inks[i] + "D9");
            }
        }
    });

    registerFx("blanket", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const top = env.floor - size * (.27 + .012 * Math.sin(t * 1.8));
        const bottom = env.floor + 2, halfWidth = size * .39;
        const left = x - halfWidth, right = x + halfWidth;
        const seam = size * .025, segment = halfWidth * 2 / 8;
        const quilt = ctx.createLinearGradient(x, top, x, bottom);
        quilt.addColorStop(0, "#F6CFDF");
        quilt.addColorStop(1, "#D9C8F1");
        ctx.beginPath();
        ctx.moveTo(left, top);
        for (let i = 0; i < 8; i++) {
            const start = left + i * segment;
            ctx.quadraticCurveTo(start + segment / 2, top - seam * 2, start + segment, top);
        }
        ctx.lineTo(right, bottom - seam);
        ctx.quadraticCurveTo(right, bottom, right - seam, bottom);
        ctx.lineTo(left + seam, bottom);
        ctx.quadraticCurveTo(left, bottom, left, bottom - seam);
        ctx.closePath();
        ctx.lineWidth = size * .012;
        paintShape(ctx, quilt, "#A990C0");
        for (let i = 0; i < 8; i++) {
            const start = left + i * segment;
            ctx.beginPath();
            ctx.moveTo(start, top + seam);
            ctx.quadraticCurveTo(start + segment / 2, top - seam, start + segment, top + seam);
            strokePath(ctx, WHITE, size * .013);
        }
        for (let i = 0; i < 5; i++) {
            const px = x + (i - 2) * size * .167;
            const py = top + (bottom - top) * .56;
            const width = size * .082, height = (bottom - top) * .39;
            ctx.lineWidth = size * .008;
            polygon(ctx, [[px - width, py], [px, py - height], [px + width, py], [px, py + height]],
                null, "#B39AC9");
            sparkle(ctx, px, py, size * .028, i % 2 ? WHITE : CREAM);
        }
    });

    registerFx("curtain", (ctx, spec, env) => {
        const { x, size } = geometry(spec, env, "center");
        const top = env.floor - size * .40;
        const points = (pairs) => pairs.map(([dx, dy]) => [x + dx * size, top + dy * size]);
        const kraft = "#E8C89E", seam = "#B98F5D";
        ctx.lineWidth = size * .013;
        ctx.lineJoin = "round";
        for (const side of [-1, 1]) {
            polygon(ctx, points([[side * .43, .01], [side * .56, -.044],
                [side * .59, .022], [side * .44, .115]]), "#F3D9B5", seam);
        }
        polygon(ctx, points([[-.45, 0], [.45, 0], [.415, .4], [-.415, .4]]), kraft, seam);
        polygon(ctx, points([[-.45, 0], [.45, 0], [.39, .085], [-.39, .085]]), "#F4D8AC", seam);
        polygon(ctx, points([[-.08, .086], [.08, .086], [.08, .235], [0, .204], [-.08, .235]]), "#F5E0BB");
        line(ctx, x - size * .36, env.floor - size * .053, x - size * .23,
            env.floor - size * .053, seam, size * .012);
        sparkle(ctx, x + size * .289, top + size * .259, size * .035, WHITE);
    });

    registerFx("stageWave", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const floor = env.floor - size * .048;
        const palette = [PINK, "#F7CBAA", CREAM, MINT, "#AEE2ED", BLUE, LAVENDER];
        for (const [i, ink] of palette.entries()) {
            const px = x + (i - 3) * size * .132;
            const height = size * (.28 + .43 * (.5 + .5 * Math.sin(t * (3 + i * .38) + i * 1.7)));
            const bar = ctx.createLinearGradient(px, floor - height, px, floor);
            bar.addColorStop(0, WHITE);
            bar.addColorStop(.23, ink);
            bar.addColorStop(1, ink + "66");
            box(ctx, px - size * .045, floor - height, size * .09, height, size * .043, bar);
        }
    });

    registerFx("puddleMelt", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const y = env.floor, rx = size * .44, ry = size * .11;
        glow(ctx, x, y, rx, ry, "#BFE4FA66", "#BFE4FA00");
        const ripple = .49 + .17 * Math.sin(t * 2.2);
        glow(ctx, x - rx * .16, y - ry * .10, rx * ripple, ry * .24, "#FFFFFF8A", "#FFFFFF00");
    });

    registerFx("fireRing", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const y = env.floor - size * .08, rx = size * .43, ry = size * .14;
        floorHalo(ctx, x, y, rx, ry, "#FFC95C");
        for (let i = 0; i < 10; i++) {
            const a = Math.PI + i * Math.PI / 9;
            const px = x + Math.cos(a) * rx, py = y + Math.sin(a) * ry;
            const height = size * (.13 + .036 * Math.sin(t * 7.1 + i * 1.9));
            const sway = Math.sin(t * 5 + i) * height * .29;
            for (const [scale, ink] of [[1, "#E8637A"], [.80, "#FF8A4C"], [.49, "#FFC95C"]]) {
                const h = height * scale;
                ctx.beginPath();
                ctx.moveTo(px - h * .37, py);
                ctx.bezierCurveTo(px - h * .61, py - h * .36, px + sway, py - h * .65, px + sway, py - h);
                ctx.bezierCurveTo(px + sway + h * .42, py - h * .48, px + h * .63, py - h * .11, px + h * .31, py);
                ctx.quadraticCurveTo(px, py + h * .22, px - h * .37, py);
                ctx.fillStyle = ink;
                ctx.fill();
            }
            const phase = unit(t * .72 + i * .21);
            sparkle(ctx, px + sway * phase, py - height - size * .15 * phase,
                size * .017 * Math.sin(Math.PI * phase), "#FFE5A8");
        }
    });

    registerFx("zenLotus", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const y = env.floor - size * .15, rx = size * .44, ry = size * .15;
        const mint = pastel(spec.color) ?? MINT;
        glow(ctx, x, y, rx * 1.12, ry * 1.28, mint + "70", mint + "00");
        for (let i = 0; i < 8; i++) {
            const a = t * .42 + i * TAU / 8;
            const point = (radius, angle) => [x + Math.cos(angle) * rx * radius, y + Math.sin(angle) * ry * radius];
            const tip = point(1, a);
            ctx.beginPath();
            ctx.moveTo(...point(.15, a));
            ctx.quadraticCurveTo(...point(.72, a - .66), ...tip);
            ctx.quadraticCurveTo(...point(.72, a + .66), ...point(.15, a));
            paintShape(ctx, i % 2 ? "#FFF8E3AD" : mint + "94");
            const phase = unit(t * .35 + i / 8);
            sparkle(ctx, tip[0], tip[1] - size * .51 * phase,
                size * .022 * Math.sin(Math.PI * phase), i % 2 ? CREAM : WHITE);
        }
    });

    registerFx("rainbowArch", (ctx, spec, env) => {
        const { x, size } = geometry(spec, env, "center");
        const y = env.floor - size * .225, radius = size * .48;
        for (const [i, ink] of [PINK, CREAM, MINT, BLUE, LAVENDER].entries()) {
            ctx.beginPath();
            ctx.arc(x, y, radius - i * size * .048, Math.PI, TAU);
            strokePath(ctx, ink, size * .05);
        }
        for (const side of [-1, 1]) cloud(ctx, x + side * size * .386, y, size * .144, "#C9D9F3", WHITE);
    });

    registerFx("starfield", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "center");
        const radius = size * .47;
        glow(ctx, x, y, radius * 1.24, radius * 1.20, "#353D7588", "#353D7500");
        const inks = [WHITE, BLUE, CREAM, LAVENDER];
        for (let i = 0; i < 18; i++) {
            const angle = i * 2.399963;
            const distance = radius * .91 * Math.sqrt((i + 1) / 18);
            const twinkle = size * (.016 + .013 * (.5 + .5 * Math.sin(t * 3.1 + i * 2.4)));
            sparkle(ctx, x + Math.cos(angle) * distance, y + Math.sin(angle) * distance, twinkle, inks[i % inks.length]);
        }
        const phase = unit(t / 3.3 + .065);
        if (phase < .21) {
            const px = x + size * (-.18 + phase * 2), py = y + size * (-.31 + phase * 1.1);
            polygon(ctx, [[px - size * .17, py - size * .084], [px, py - size * .019],
                [px - size * .014, py + size * .02]], "#E5EBFFB3");
            sparkle(ctx, px, py, size * .036, WHITE);
        }
    });

    registerFx("cloudPad", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const breathe = Math.sin(t * 1.2);
        const y = env.floor - size * (.08 + .015 * breathe), r = size * (.41 + .015 * breathe);
        glow(ctx, x, y + size * .07, r * 1.1, size * .13, "#C7C0E66F", "#C7C0E600");
        cloud(ctx, x, y, r, "#DCE4F1", "#FFF8ED");
        for (const [dx, dy, width, height] of [[-.54, -.08, .25, .21], [-.15, -.18, .31, .26],
            [.23, -.14, .31, .24], [.66, -.05, .24, .18]]) {
            glow(ctx, x + r * dx, y + r * dy, r * width, r * height, "#FFFFFF", "#FFFFFF00");
        }
    });

    registerFx("windGust", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "center");
        for (let i = 0; i < 3; i++) {
            const phase = unit(t * .92 + i / 3);
            const px = x + size * (phase - .5) * .25;
            const py = y + size * (.30 - i * .24 + .05 * Math.sin(phase * TAU));
            ctx.beginPath();
            ctx.moveTo(px - size * .54, py + size * .055);
            ctx.bezierCurveTo(px - size * .22, py - size * .18, px + size * .18, py + size * .07, px + size * .43, py - size * .055);
            ctx.quadraticCurveTo(px + size * .60, py - size * .11, px + size * .49, py - size * .19);
            strokePath(ctx, "#9BD4ED80", size * .025);
            strokePath(ctx, "#E7FAFFE0", size * .009);
            sparkle(ctx, px + size * .38, py - size * .10, size * (.019 + .018 * Math.sin(phase * Math.PI)), "#D1F3FF");
            sparkle(ctx, px - size * .41, py - size * .033, size * .023, WHITE);
        }
    });

    registerFx("constellation", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const points = [[-.43, -.08], [-.30, -.30], [-.03, -.36], [.22, -.27], [.44, -.12]]
            .map(([dx, dy]) => [x + dx * size, env.starY + dy * size]);
        ctx.beginPath();
        ctx.setLineDash([size * .012, size * .034]);
        ctx.moveTo(...points[0]);
        for (const point of points.slice(1)) ctx.lineTo(...point);
        strokePath(ctx, "#FFDE96B0", size * .009);
        ctx.setLineDash([]);
        for (const [i, [px, py]] of points.entries()) {
            const r = size * (.034 + .012 * Math.sin(t * 3.2 + i * 1.5));
            glow(ctx, px, py, r * 2.5, r * 2.5, "#FFD58677", "#FFD58600");
            sparkle(ctx, px, py, r, "#FFE29A");
            sparkle(ctx, px, py, r * .46, WHITE);
        }
    });

    registerFx("confetti", (ctx, spec, env) => {
        const { x, size, t } = geometry(spec, env, "center");
        const inks = ["#F7B9D0", "#FFE4A2", "#A8E0DE", "#CBB9F0", "#BFE4FA"];
        particles(spec, 16, (i, count) => {
            const phase = unit(t * (.63 + i % 3 * .046) + i / count);
            const side = i % 2 ? 1 : -1;
            const px = x + side * size * (.21 + unit(i * .618) * .32) + size * .045 * Math.sin(phase * TAU + i);
            const py = env.starY + size * (phase * .91 - .40);
            const r = size * (.017 + .008 * Math.sin(phase * Math.PI)), ink = inks[i % inks.length];
            if (i % 3 === 0) {
                sparkle(ctx, px, py, r * 1.38, ink, t * 2 + i);
            } else {
                const curl = r * Math.cos(phase * TAU * 2 + i);
                ctx.beginPath();
                ctx.moveTo(px - curl, py - r);
                ctx.quadraticCurveTo(px + r, py - r * .22, px, py);
                ctx.quadraticCurveTo(px - r, py + r * .35, px + curl, py + r);
                strokePath(ctx, ink, r * .58);
            }
        });
    });

    registerFx("clones", (_ctx, spec, env) => {
        const t = env.t * (spec.speed ?? 1);
        if (spec.mode === "echo") {
            env.drawGhost?.(-.34 - .034 * Math.sin(t * 3), .22);
            env.drawGhost?.(-.19 - .021 * Math.sin(t * 3), .38);
        } else if (spec.mode === "orbit") {
            const dx = Math.sin(t * 2.4) * .32;
            env.drawGhost?.(-dx, .29);
            env.drawGhost?.(dx, .46);
        } else {
            const dx = .28 + .04 * Math.sin(t * 3);
            env.drawGhost?.(-dx, .43);
            env.drawGhost?.(dx, .43);
        }
    });

    registerFx("speedBurst", (ctx, spec, env) => {
        const { x, y, size, t } = geometry(spec, env, "center");
        const inks = ["#A797CB", "#8ABBD8", "#B68FB7"];
        for (let i = 0; i < 12; i++) {
            const a = (i + .5) * TAU / 12;
            const inner = size * (.38 + .035 * Math.sin(t * 7 + i));
            const outer = size * (.54 + .055 * Math.sin(i * 2.3));
            const dx = Math.cos(a), dy = Math.sin(a);
            const width = size * (i % 2 ? .022 : .017);
            polygon(ctx, [[x + dx * inner, y + dy * inner],
                [x + dx * outer - dy * width, y + dy * outer + dx * width],
                [x + dx * outer + dy * width, y + dy * outer - dx * width]], inks[i % inks.length]);
        }
    });

    const api = {
        registerFx, registerProp, hasFx, hasProp, listFx, listProps, drawFx, drawFxList, anchorPoint, MAX_PARTICLES,
        registerFace, hasFace, listFaces, drawFace,
        registerAccessory, hasAccessory, listAccessories, drawAccessory, drawToy, TOY_KINDS,
    };
    if (typeof window !== "undefined") window.DeskPetFx = api;
    if (typeof module !== "undefined") module.exports = api;
})();
