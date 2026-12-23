// C++11 smoke test for a cross GCC on Solaris 2.6 to 9 (after the Tru64 GCC 5.5 test list).
#include <cstdio>
#include <string>
#include <vector>
#include <map>
#include <stdexcept>
#include <typeinfo>
#include <thread>
#include <mutex>
#include <condition_variable>
#include <future>
#include <chrono>
#include <atomic>
#include <sstream>
struct B { virtual ~B() {} };
struct D : B {};
static int fails;
// A static constructor: runs only if the linker keeps it where the runtime linker or crt looks.
struct G { int v; G() : v(42) {} };
static G g;
#define CHECK(c) do { if (!(c)) { std::printf("FAIL %s\n", #c); ++fails; } else std::printf("ok   %s\n", #c); } while (0)
int main() {
  CHECK(g.v == 42);
  B *b = new D;
  CHECK(dynamic_cast<D *>(b) != nullptr);
  CHECK(std::string(typeid(*b).name()) == typeid(D).name());
  delete b;
  bool caught = false;
  try { throw std::runtime_error("boom"); } catch (const std::exception &e) { caught = std::string(e.what()) == "boom"; }
  CHECK(caught);
  std::vector<int> v{3, 1, 2};
  std::map<std::string, int> m{{"a", 1}, {"b", 2}};
  std::string s = "x"; for (int i : v) { std::ostringstream os; os << i; s += os.str(); }
#ifdef _GLIBCXX_USE_C99
  CHECK(std::to_string(42) == "42");
#else
  std::printf("SKIP std::to_string (no _GLIBCXX_USE_C99)\n");
#endif
  CHECK(s == "x312" && m["b"] == 2 && v.size() == 3);
  std::mutex mu; std::condition_variable cv; bool ready = false; std::atomic<int> n(0);
  std::vector<std::thread> ts;
  for (int i = 0; i < 4; ++i) ts.emplace_back([&] { std::unique_lock<std::mutex> l(mu); cv.wait(l, [&] { return ready; }); ++n; });
  { std::lock_guard<std::mutex> l(mu); ready = true; } cv.notify_all();
  for (auto &t : ts) t.join();
  CHECK(n == 4);
#if ATOMIC_INT_LOCK_FREE > 1 || __GNUC__ >= 7  // libstdc++ < 7 has no <future> without lock-free int atomics (SPARC V8)
  auto f = std::async(std::launch::async, [] { return 6 * 7; });
  CHECK(f.get() == 42);
  std::promise<int> p; auto pf = p.get_future();
  std::thread pt([&] { std::this_thread::sleep_for(std::chrono::milliseconds(50)); p.set_value(7); });
  CHECK(pf.get() == 7); pt.join();
#else
  std::printf("SKIP async/future/promise (ATOMIC_INT_LOCK_FREE=%d)\n", ATOMIC_INT_LOCK_FREE);
#endif
  auto t0 = std::chrono::steady_clock::now(); std::this_thread::sleep_for(std::chrono::milliseconds(20));
  CHECK(std::chrono::steady_clock::now() - t0 >= std::chrono::milliseconds(15));
  std::printf("RESULT %s fails=%d\n", fails ? "FAIL" : "PASS", fails);
  return fails != 0;
}
