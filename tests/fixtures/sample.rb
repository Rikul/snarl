require "set"

def classify(a, b, c)
  if a > 0 && b > 0
    for x in c
      if x
        return 1
      end
    end
  elsif b
    return 2
  else
    return 3
  end
  case a
  when 1
    nil
  when 2
    nil
  else
    nil
  end
  return 0
end

def simple
  1
end
