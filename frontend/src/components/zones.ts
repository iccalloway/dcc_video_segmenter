// Zones 1 to 10 run down the sheet from the hog line to the back line, as in the
// usual draw weight chart: 1 to 3 share the ice in front of the house, 4 to 10 end
// at the rings on the centre line. They only say how far a stone came, not how wide.

/** Where each zone ends, from zone 1's far side to zone 9's; y is in feet from the tee line. */
export function zoneEdges(hog: number): number[] {
  const third = (hog - 6) / 3;
  return [hog - third, hog - 2 * third, 6, 4, 2, 0.5, -0.5, -2, -4];
}

/** The zone a stone's centre is in. */
export const zone = (y: number, hog: number) => 1 + zoneEdges(hog).filter((edge) => y < edge).length;
