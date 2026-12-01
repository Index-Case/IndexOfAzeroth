// The Index of Azeroth. Copyright 2026 Index Case <indexofazeroth@pm.me>. PolyForm Strict 1.0.0, see LICENSE.md.
"use strict";
const DRAG_QUALITY = { judge: 600, fewest: 3, hitch: 1.5, smooth: 1000 / 60, rest: 250 };
const DRAG_STEPS = [{ part: "light" }, { scale: 0.75 }, { part: "trees" }, { part: "names" }, { scale: 0.5 }];

class DragQuality {
  constructor({ steps = DRAG_STEPS, changed = () => {} } = {}) {
    this.steps = steps;
    this.changed = changed;
    this.level = 0;
    this.last = null;
    this.gaps = [];
    this.reached = [];
    this.moved = null;
    this.on = true;
  }
  enable(on) {
    this.on = on;
    if (!on) this.frame(0, false);
  }
  frame(now, yours, capMs = 0, idle = 0) {
    if (!yours || !this.on) {
      if (this.last != null) this.moved = this.report();
      this.last = null;
      this.gaps = [];
      this.reached = [];
      return this.set(0);
    }
    const gap = this.last == null || idle >= DRAG_QUALITY.rest ? null : now - this.last;
    this.last = now;
    if (gap == null) {
      this.gaps = [];
      return false;
    }
    const r = (this.reached[this.level] ||= { frames: 0, ms: 0 });
    r.frames++;
    r.ms += gap;
    this.gaps.push(gap);
    const span = () => this.gaps.reduce((a, b) => a + b, 0);
    while (this.gaps.length > DRAG_QUALITY.fewest && span() - this.gaps[0] >= DRAG_QUALITY.judge) this.gaps.shift();
    if (this.gaps.length < DRAG_QUALITY.fewest || span() < DRAG_QUALITY.judge) return false;
    const middle = [...this.gaps].sort((a, b) => a - b)[Math.floor(this.gaps.length / 2)];
    if (middle <= DRAG_QUALITY.hitch * (capMs || DRAG_QUALITY.smooth) || this.level >= this.steps.length) return false;
    this.gaps = [];
    return this.set(this.level + 1);
  }
  set(level) {
    if (level === this.level) return false;
    this.level = level;
    this.changed();
    return true;
  }
  has(part) {
    return !this.steps.slice(0, this.level).some((s) => s.part === part);
  }
  scale() {
    return this.steps.slice(0, this.level).reduce((k, s) => s.scale ?? k, 1);
  }
  report() {
    return { level: this.level, steps: this.steps.slice(0, this.level).map((s) => s.part || `resolution ${s.scale}`),
      fps: this.reached.map((r) => Math.round(10000 * r.frames / r.ms) / 10) };
  }
}

if (typeof module === "object") module.exports = { DRAG_QUALITY, DRAG_STEPS, DragQuality };
