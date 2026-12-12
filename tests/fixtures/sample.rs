use std::fmt;

fn classify(a: i32, b: i32, c: &[i32]) -> i32 {
    if a > 0 && b > 0 {
        for x in c {
            if *x > 0 {
                return 1;
            }
        }
    } else if b > 0 {
        return 2;
    } else {
        return 3;
    }
    match a {
        1 => {}
        2 => {}
        _ => {}
    }
    return 0;
}

fn simple() -> i32 { 1 }
