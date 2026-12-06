// Terrace player case
// Raspberry Pi Touch Display 2, 7-inch portrait, with a Pi 5 on its standoffs.
//
// Glass and pan sizes follow the June 2026 Touch Display 2 product brief.
// Raspberry Pi marks that drawing as approximate, so print the gauge and
// try the real panel before committing to the long shell print.
//
// Mount the Pi with its USB-C port toward the cable notch. That notch is
// the bottom of the player. Rotate the desktop in software if the picture
// comes up upside down.

/* [Export] */
part = "front"; // [front, back, stand, gauge]

/* [Fit] */
// Extra room around the glass, in millimetres, shared by both sides.
fit = 0.8;
// Rear of the display pan, measured from the front of the glass.
// Back will not close: increase this. Glass rattles: decrease it.
pan_z = 8.5;

/* [Hidden] */
$fn = 64;

glass_w = 120.24;
glass_h = 189.32;
glass_r = 8;

wall = 8;
lip = 1.8;
open_w = 90;
open_h = 157;
open_r = 6;

// Clearance behind the glass face for the display, the Pi, and USB plugs.
cavity = 36;
back_t = 4.2;

notch_w = 14;
notch_h = 8;

pocket_w = glass_w + fit;
pocket_h = glass_h + fit;
outer_w = pocket_w + 2 * wall;
outer_h = pocket_h + 2 * wall;
outer_r = 14;
front_d = lip + cavity;
case_d = front_d + back_t;

pan_w = 99.71;
pan_h = 168.55;
pad_h = front_d - (lip + pan_z);

module rounded_2d(w, h, r) {
  offset(r = r) offset(delta = -r) square([w, h]);
}

module slab(w, h, d, r) {
  linear_extrude(height = d) rounded_2d(w, h, r);
}

module screw_points() {
  for (x = [wall / 2, outer_w - wall / 2])
    for (y = [40, outer_h - 40])
      translate([x, y, 0]) children();
}

module front() {
  difference() {
    slab(outer_w, outer_h, front_d, outer_r);
    translate([wall, wall, lip])
      slab(pocket_w, pocket_h, front_d, glass_r + fit / 2);
    translate([(outer_w - open_w) / 2, (outer_h - open_h) / 2, -1])
      slab(open_w, open_h, lip + 2, open_r);
    // Cable leaves the bottom edge. The notch is open toward the back
    // so the lead drops in before the back plate goes on.
    translate([(outer_w - notch_w) / 2, -1, front_d - notch_h])
      cube([notch_w, wall + 2, notch_h + 1]);
    screw_points()
      translate([0, 0, front_d - 9])
        cylinder(h = 9.2, d = 2.6);
  }
}

module back() {
  difference() {
    union() {
      slab(outer_w, outer_h, back_t, outer_r);
      // Pads land on the four corners of the display pan, away from the Pi.
      // They point up for printing. Overlap the plate so the union is solid.
      inset = 16;
      px = (outer_w - pan_w) / 2;
      py = (outer_h - pan_h) / 2;
      for (x = [px + inset, px + pan_w - inset])
        for (y = [py + inset, py + pan_h - inset])
          translate([x, y, back_t - 0.2])
            cylinder(h = pad_h + 0.2, d = 10);
    }
    screw_points() {
      translate([0, 0, -1])
        cylinder(h = back_t + 2, d = 3.4);
      translate([0, 0, -0.1])
        cylinder(h = 2.5, d1 = 6.8, d2 = 3.4);
    }
    for (i = [-1:1])
      translate([outer_w / 2 - 22, outer_h - 34 - i * 7, -1])
        cube([44, 2.4, back_t + 2]);
  }
}

module stand() {
  lean = 12;
  slot_w = outer_w + 1.8;
  slot_t = case_d + 1.6;
  side = 9;
  total_w = slot_w + 2 * side;
  base_d = 122;
  body_h = 58;

  difference() {
    hull() {
      for (x = [14, total_w - 14])
        for (y = [14, base_d - 14])
          translate([x, y, 0])
            cylinder(h = body_h, r = 14);
    }
    // Slot leans back 12 degrees. Open at the top, floor above the base.
    translate([side, 34, 18])
      rotate([-lean, 0, 0])
        cube([slot_w, slot_t, 100]);
    // Cable leaves toward the rear of the stand.
    translate([(total_w - 18) / 2, 30, 8])
      cube([18, base_d, 22]);
    // Drop the front wall so it catches the player without covering the screen.
    translate([-2, -2, 30])
      cube([total_w + 4, 35.5, 40]);
  }
}

// Corner check. A real display corner should seat on the floor of the pocket.
module gauge() {
  difference() {
    slab(48, 48, 12, 3);
    translate([14, 14, 3])
      slab(48, 48, 12, glass_r + 0.3);
  }
}

echo("CASE_MM", outer_w, outer_h, case_d);
echo("PAD_MM", pad_h);
echo("PART", part);

if (part == "front") front();
else if (part == "back") back();
else if (part == "stand") stand();
else if (part == "gauge") gauge();
else echo("Set part to front, back, stand, or gauge.");
