#include <vector>

class Sample {
 public:
  int classify(int a, int b, const std::vector<int>& c) {
    if (a > 0 && b > 0) {
      for (int x : c) {
        if (x) { return 1; }
      }
    } else if (b > 0) {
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
};

int simple() { return 1; }
