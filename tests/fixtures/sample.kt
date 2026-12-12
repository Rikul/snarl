import kotlin.math.abs

fun classify(a: Int, b: Int, c: List<Int>): Int {
    if (a > 0 && b > 0) {
        for (x in c) {
            if (x > 0) {
                return 1
            }
        }
    } else if (b > 0) {
        return 2
    } else {
        return 3
    }
    when (a) {
        1 -> println(1)
        2 -> println(2)
        else -> println(0)
    }
    return 0
}

fun simple(): Int { return 1 }
