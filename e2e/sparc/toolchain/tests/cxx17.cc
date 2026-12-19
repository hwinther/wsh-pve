// C++14/17 test for GCC 7 and later on Solaris (SPARC V8): what GCC 5 could not give V8 code
// (<future>, std::async, std::promise, std::exception_ptr) plus some C++14 and C++17 library parts.
#include <any>
#include <atomic>
#include <chrono>
#include <cstdio>
#include <exception>
#include <future>
#include <map>
#include <memory>
#include <mutex>
#include <optional>
#include <shared_mutex>
#include <stdexcept>
#include <string>
#include <string_view>
#include <thread>
#include <tuple>
#include <variant>
#include <vector>
static int fails;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s\n", #c); ++fails; } else std::printf("ok   %s\n", #c); } while (0)
template <typename T> constexpr auto kind(T) { if constexpr (sizeof(T) == 1) return 'c'; else return 'w'; }
int main() {
  // <future>: async, promise, packaged_task, an exception carried across threads
  auto f = std::async(std::launch::async, [] { return 6 * 7; });
  CHECK(f.get() == 42);
  std::promise<int> p; auto pf = p.get_future();
  std::thread pt([&] { std::this_thread::sleep_for(std::chrono::milliseconds(50)); p.set_value(7); });
  CHECK(pf.get() == 7); pt.join();
  std::packaged_task<int(int)> task([](int x) { return x + 1; }); auto tf = task.get_future();
  std::thread(std::move(task), 41).join();
  CHECK(tf.get() == 42);
  auto bad = std::async(std::launch::async, []() -> int { throw std::runtime_error("far"); });
  bool far = false;
  try { bad.get(); } catch (const std::runtime_error &e) { far = std::string(e.what()) == "far"; }
  CHECK(far);
  // std::exception_ptr
  std::exception_ptr ep;
  try { throw std::logic_error("kept"); } catch (...) { ep = std::current_exception(); }
  bool kept = false;
  try { std::rethrow_exception(ep); } catch (const std::logic_error &e) { kept = std::string(e.what()) == "kept"; }
  CHECK(kept);
  // C++14: make_unique, generic lambdas, shared_timed_mutex, return type deduction
  auto up = std::make_unique<std::vector<int>>(3, 5);
  auto add = [](auto a, auto b) { return a + b; };
  CHECK(add(up->at(0), 2) == 7 && add(std::string("a"), "b") == "ab");
  std::shared_timed_mutex sm; { std::shared_lock<std::shared_timed_mutex> r(sm); }
  { std::unique_lock<std::shared_timed_mutex> w(sm); }
  CHECK(kind('x') == 'c' && kind(1) == 'w');
  // C++17: optional, variant, any, string_view, structured bindings, shared_mutex
  std::optional<int> o; CHECK(!o && o.value_or(3) == 3);
  std::variant<int, std::string> v = std::string("v"); CHECK(std::get<std::string>(v) == "v");
  std::any a = 5; CHECK(std::any_cast<int>(a) == 5);
  std::string_view sv = "hello world"; CHECK(sv.substr(6) == "world");
  std::map<std::string, int> m{{"k", 9}};
  for (auto &[key, val] : m) CHECK(key == "k" && val == 9);
  auto [x, y] = std::make_tuple(1, 2.5); CHECK(x == 1 && y == 2.5);
  std::shared_mutex shm; { std::shared_lock<std::shared_mutex> r(shm); }
#if _GLIBCXX_USE_C99_STDIO  // GCC 7 needs only the C99 stdio part for std::to_string (defined, maybe empty)
  CHECK(std::to_string(42) == "42" && std::to_string(1.5).substr(0, 3) == "1.5");
#else
  std::printf("SKIP std::to_string (no _GLIBCXX_USE_C99_STDIO)\n");
#endif
  std::atomic<long long> wide(1); wide += 1;
  CHECK(wide.load() == 2);
  std::printf("lock-free int=%d llong=%d\n", ATOMIC_INT_LOCK_FREE, ATOMIC_LLONG_LOCK_FREE);
  std::printf("RESULT %s fails=%d\n", fails ? "FAIL" : "PASS", fails);
  return fails != 0;
}
