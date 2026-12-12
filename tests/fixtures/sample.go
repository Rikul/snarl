package sample

import "fmt"

func classify(a, b int, c []int) int {
	if a > 0 && b > 0 {
		for _, x := range c {
			if x > 0 {
				return 1
			}
		}
	} else if b > 0 {
		return 2
	} else {
		return 3
	}
	switch a {
	case 1:
	case 2:
	default:
	}
	return 0
}

func simple() int { return 1 }
