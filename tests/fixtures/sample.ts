import x from "y";

export function classify(a: number, b: number, c: number[]): number {
  if (a > 0 && b > 0) {
    for (const x of c) {
      if (x) { return 1; }
    }
  } else if (b) {
    return 2;
  } else {
    return 3;
  }
  switch (a) {
    case 1: break;
    case 2: break;
    default: break;
  }
  return 0;
}

function simple(): number { return 1; }
