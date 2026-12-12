<?php
use Foo\Bar;

function classify($a, $b, $c) {
    if ($a > 0 && $b > 0) {
        foreach ($c as $x) {
            if ($x) { return 1; }
        }
    } elseif ($b) {
        return 2;
    } else {
        return 3;
    }
    switch ($a) {
        case 1: break;
        case 2: break;
        default: break;
    }
    return 0;
}

function simple() { return 1; }
