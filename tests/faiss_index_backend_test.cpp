#include "faiss_index_backend.h"
#include <cmath>
#include <cstdio> // for std::remove
#include <filesystem>
#include <fstream>
#include <gtest/gtest.h>
#include <stdexcept>
#include <string>
#include <vector>

class FaissIndexBackendTest : public ::testing::Test {
protected:
  void SetUp() override {
    // Create some dummy synthetic price data
    for (int i = 0; i < 200; ++i) {
      dummy_prices.push_back(100.0f + i * 0.5f);
      RowMetadata meta;
      meta.timestamp = "2023-01-01 " + std::to_string(i) + ":00:00";
      dummy_metadata.push_back(meta);
    }
  }

  void TearDown() override {
    // Cleanup the temporary file if it exists
    if (std::filesystem::exists(temp_index_path)) {
      std::filesystem::remove(temp_index_path);
    }
    std::string temp_meta_path = temp_index_path + ".meta";
    if (std::filesystem::exists(temp_meta_path)) {
      std::filesystem::remove(temp_meta_path);
    }
  }

  std::vector<float> dummy_prices;
  std::vector<RowMetadata> dummy_metadata;
  const std::string temp_index_path = "test_index.index";
  const int window_size = 10;
};

TEST_F(FaissIndexBackendTest, BuildIndexRequiresInstrument) {
  FaissIndexBackend backend;
  EXPECT_THROW(
      backend.build_index({dummy_prices}, dummy_metadata, window_size, ""),
      std::invalid_argument);
  EXPECT_THROW(
      backend.build_index({dummy_prices}, dummy_metadata, window_size, "   \t "),
      std::invalid_argument);
  EXPECT_THROW(
      backend.build_index({dummy_prices}, dummy_metadata, window_size, "A,B"),
      std::invalid_argument);
  EXPECT_THROW(
      backend.build_index({dummy_prices}, dummy_metadata, window_size, "A\nB"),
      std::invalid_argument);
  EXPECT_THROW(
      backend.build_index({dummy_prices}, dummy_metadata, window_size, "A\rB"),
      std::invalid_argument);
  EXPECT_EQ(backend.get_total_vectors(), 0);
  EXPECT_EQ(backend.get_total_metadata(), 0);
}

TEST_F(FaissIndexBackendTest, BuildIndexStoresVectors) {
  FaissIndexBackend backend;
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
  // For 200 points and window 10, extract_and_normalize_patterns gives 191
  // patterns.
  EXPECT_EQ(backend.get_total_vectors(), 191);
  EXPECT_EQ(backend.get_total_metadata(), 191);
}

TEST_F(FaissIndexBackendTest, SaveAndLoadMaintainsData) {
  // 1. Build and save
  {
    FaissIndexBackend backend;
    backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
    EXPECT_EQ(backend.get_total_vectors(), 191);
    backend.save_index(temp_index_path);
    bool index_exists = std::filesystem::exists(temp_index_path);
    bool meta_exists = std::filesystem::exists(temp_index_path + ".meta");
    EXPECT_TRUE(index_exists);
    EXPECT_TRUE(meta_exists);
  }

  // 2. Load into new instance
  {
    FaissIndexBackend loader_backend;
    loader_backend.load_index(temp_index_path, window_size);
    EXPECT_EQ(loader_backend.get_total_vectors(), 191);
    EXPECT_EQ(loader_backend.get_total_metadata(), 191);
  }
}

TEST_F(FaissIndexBackendTest, InstrumentSurvivesSaveAndLoad) {
  {
    FaissIndexBackend backend;
    backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
    backend.save_index(temp_index_path);
  }

  std::ifstream meta_in(temp_index_path + ".meta");
  std::string first_line;
  ASSERT_TRUE(std::getline(meta_in, first_line));
  EXPECT_EQ(first_line, "v2");

  FaissIndexBackend loader;
  loader.load_index(temp_index_path, window_size);
  ASSERT_EQ(loader.get_total_vectors(), 191);

  std::vector<float> target_query(dummy_prices.begin(),
                                  dummy_prices.begin() + window_size);
  auto results = loader.search({target_query}, 1, window_size);
  ASSERT_EQ(results.size(), 1);
  EXPECT_EQ(results[0].metadata.instrument, "^NSEI");
  EXPECT_EQ(results[0].metadata.start_date, dummy_metadata[0].timestamp);
  EXPECT_EQ(results[0].metadata.end_date,
            dummy_metadata[window_size - 1].timestamp);
}

TEST_F(FaissIndexBackendTest, LoadFailsOnDimensionMismatch) {
  FaissIndexBackend backend;
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
  backend.save_index(temp_index_path);

  FaissIndexBackend loader_backend;
  testing::internal::CaptureStderr();
  // Try to load a window_size=10 index with window_size=20
  loader_backend.load_index(temp_index_path, 20);
  std::string output = testing::internal::GetCapturedStderr();

  EXPECT_NE(output.find("is not a multiple of window size"), std::string::npos);
  EXPECT_EQ(loader_backend.get_total_vectors(), 0);
}

TEST_F(FaissIndexBackendTest, LoadFailsWithoutV2Header) {
  FaissIndexBackend backend;
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
  backend.save_index(temp_index_path);

  // 1. Legacy v1 headerless metadata
  {
    std::ofstream v1_meta(temp_index_path + ".meta");
    for (int i = 0; i < 191; ++i) {
      v1_meta << "2023-01-01,2023-01-10\n";
    }
  }
  {
    FaissIndexBackend loader;
    testing::internal::CaptureStderr();
    loader.load_index(temp_index_path, window_size);
    std::string err = testing::internal::GetCapturedStderr();
    EXPECT_NE(err.find("v2"), std::string::npos);
    EXPECT_EQ(loader.get_total_vectors(), 0);
    EXPECT_EQ(loader.get_total_metadata(), 0);
  }

  // 2. Empty metadata file
  {
    std::ofstream empty_meta(temp_index_path + ".meta");
  }
  {
    FaissIndexBackend loader;
    testing::internal::CaptureStderr();
    loader.load_index(temp_index_path, window_size);
    std::string err = testing::internal::GetCapturedStderr();
    EXPECT_NE(err.find("v2"), std::string::npos);
    EXPECT_EQ(loader.get_total_vectors(), 0);
    EXPECT_EQ(loader.get_total_metadata(), 0);
  }

  // 3. Missing metadata file
  std::filesystem::remove(temp_index_path + ".meta");
  {
    FaissIndexBackend loader;
    testing::internal::CaptureStderr();
    loader.load_index(temp_index_path, window_size);
    std::string err = testing::internal::GetCapturedStderr();
    EXPECT_NE(err.find("v2"), std::string::npos);
    EXPECT_EQ(loader.get_total_vectors(), 0);
    EXPECT_EQ(loader.get_total_metadata(), 0);
  }
}

TEST_F(FaissIndexBackendTest, SearchReturnsValidResults) {
  FaissIndexBackend backend;
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");

  // Create a target query matching the very first window (normalized)
  std::vector<float> target_query(dummy_prices.begin(),
                                  dummy_prices.begin() + window_size);

  auto results = backend.search({target_query}, 3, window_size);

  ASSERT_EQ(results.size(), 3);

  // The closest match should be exactly the first pattern at index 0
  // whose distance to itself should be 0 (or close to floating point precision)
  EXPECT_EQ(results[0].index, 0);
  EXPECT_LE(results[0].distance, 1e-5);
  EXPECT_EQ(results[0].metadata.instrument, "^NSEI");
  EXPECT_EQ(results[0].metadata.start_date, dummy_metadata[0].timestamp);
}

TEST_F(FaissIndexBackendTest, SearchIncludesConfidenceScore) {
  FaissIndexBackend backend;
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");

  // Query with the very first window — it is an exact match of itself
  std::vector<float> target_query(dummy_prices.begin(),
                                  dummy_prices.begin() + window_size);
  auto results = backend.search({target_query}, 5, window_size);

  ASSERT_FALSE(results.empty());

  for (const auto &res : results) {
    // Every confidence score must be in [0, 100]
    EXPECT_GE(res.confidence_score, 0.0f);
    EXPECT_LE(res.confidence_score, 100.0f);
  }

  // The top result is an exact self-match (distance ≈ 0) → must be ≥ 99%
  EXPECT_GE(results[0].confidence_score, 99.0f);
}

TEST_F(FaissIndexBackendTest, AppendsToExistingIndex) {
  FaissIndexBackend backend;
  // First build
  backend.build_index({dummy_prices}, dummy_metadata, window_size, "^NSEI");
  long initial_vectors = backend.get_total_vectors();
  EXPECT_EQ(initial_vectors, 191);
  
  // Create another set of dummy data to append
  std::vector<float> more_prices;
  std::vector<RowMetadata> more_metadata;
  for (int i = 0; i < 50; ++i) {
    more_prices.push_back(200.0f + i * 0.5f);
    RowMetadata meta;
    meta.timestamp = "2023-02-01 " + std::to_string(i) + ":00:00";
    more_metadata.push_back(meta);
  }
  
  // Second build (should append)
  backend.build_index({more_prices}, more_metadata, window_size, "^NSEBANK");
  long final_vectors = backend.get_total_vectors();
  long expected_additional = 50 - window_size + 1; // 41
  
  EXPECT_EQ(final_vectors, initial_vectors + expected_additional);
  EXPECT_EQ(backend.get_total_metadata(), initial_vectors + expected_additional);
}

TEST_F(FaissIndexBackendTest, AppendSecondInstrumentKeepsBoth) {
  const int w = 5;
  // Distinct non-linear shapes so each query matches its own instrument cleanly
  std::vector<float> nsei_prices = {10.0f, 30.0f, 15.0f, 40.0f, 20.0f, 25.0f};
  std::vector<RowMetadata> nsei_meta = {
      {"2024-01-01"}, {"2024-01-02"}, {"2024-01-03"},
      {"2024-01-04"}, {"2024-01-05"}, {"2024-01-06"}};

  std::vector<float> bank_prices = {50.0f, 45.0f, 35.0f, 20.0f, 60.0f, 10.0f};
  std::vector<RowMetadata> bank_meta = {
      {"2024-02-01"}, {"2024-02-02"}, {"2024-02-03"},
      {"2024-02-04"}, {"2024-02-05"}, {"2024-02-06"}};

  FaissIndexBackend backend;
  backend.build_index({nsei_prices}, nsei_meta, w, "^NSEI");
  backend.build_index({bank_prices}, bank_meta, w, "^NSEBANK");

  // Dimension mismatch (2 features instead of 1) throws invalid_argument
  EXPECT_THROW(
      backend.build_index({bank_prices, bank_prices}, bank_meta, w, "ERR"),
      std::invalid_argument);

  EXPECT_EQ(backend.get_total_vectors(), 4);
  backend.save_index(temp_index_path);

  FaissIndexBackend loader;
  loader.load_index(temp_index_path, w);
  ASSERT_EQ(loader.get_total_vectors(), 4);

  std::vector<float> q_nsei(nsei_prices.begin(), nsei_prices.begin() + w);
  auto res1 = loader.search({q_nsei}, 1, w);
  ASSERT_EQ(res1.size(), 1);
  EXPECT_EQ(res1[0].metadata.instrument, "^NSEI");
  EXPECT_EQ(res1[0].metadata.start_date, "2024-01-01");
  EXPECT_EQ(res1[0].metadata.end_date, "2024-01-05");

  std::vector<float> q_bank(bank_prices.begin(), bank_prices.begin() + w);
  auto res2 = loader.search({q_bank}, 1, w);
  ASSERT_EQ(res2.size(), 1);
  EXPECT_EQ(res2[0].metadata.instrument, "^NSEBANK");
  EXPECT_EQ(res2[0].metadata.start_date, "2024-02-01");
  EXPECT_EQ(res2[0].metadata.end_date, "2024-02-05");
}

TEST_F(FaissIndexBackendTest, SearchReturnsEmptyOnDimensionOrFeatureMismatch) {
  const int w = 5;
  std::vector<float> close_series = {10.0f, 20.0f, 15.0f, 30.0f, 25.0f, 35.0f};
  std::vector<float> vol_series = {100.0f, 200.0f, 150.0f, 300.0f, 250.0f, 350.0f};
  std::vector<RowMetadata> meta = {
      {"2024-01-01"}, {"2024-01-02"}, {"2024-01-03"},
      {"2024-01-04"}, {"2024-01-05"}, {"2024-01-06"}};

  FaissIndexBackend backend;
  backend.build_index({close_series, vol_series}, meta, w, "^NSEI");
  ASSERT_EQ(backend.get_total_vectors(), 2);

  std::vector<float> q1(close_series.begin(), close_series.begin() + w);
  std::vector<float> q2(vol_series.begin(), vol_series.begin() + w);

  // 1-feature query against 2-feature index must return empty
  EXPECT_TRUE(backend.search({q1}, 1, w).empty());

  // 3-feature query against 2-feature index must return empty
  EXPECT_TRUE(backend.search({q1, q2, q1}, 1, w).empty());

  // Mismatched inner vector length (feature[1] != window_size) must return empty
  std::vector<float> short_q = {1.0f, 2.0f};
  EXPECT_TRUE(backend.search({q1, short_q}, 1, w).empty());

  // Non-positive window_size or k_neighbors must return empty
  EXPECT_TRUE(backend.search({q1, q2}, 1, 0).empty());
  EXPECT_TRUE(backend.search({q1, q2}, 0, w).empty());

  // Valid 2-feature query succeeds
  auto valid = backend.search({q1, q2}, 1, w);
  ASSERT_EQ(valid.size(), 1u);
  EXPECT_EQ(valid[0].metadata.instrument, "^NSEI");
}

namespace {

std::vector<RowMetadata> make_sequential_dates(int year, int month, int start_day,
                                               int count) {
  static const int kDaysInMonth[] = {0,  31, 29, 31, 30, 31, 30,
                                     31, 31, 30, 31, 30, 31};
  std::vector<RowMetadata> out;
  out.reserve(count);
  int y = year;
  int m = month;
  int d = start_day;
  for (int i = 0; i < count; ++i) {
    char buf[16];
    std::snprintf(buf, sizeof(buf), "%04d-%02d-%02d", y, m, d);
    out.push_back({std::string(buf)});
    ++d;
    if (d > kDaysInMonth[m]) {
      d = 1;
      ++m;
      if (m > 12) {
        m = 1;
        ++y;
      }
    }
  }
  return out;
}

bool windows_overlap(const WindowMetadata &meta, const QueryExclusion &excl) {
  if (excl.start_date.empty() && excl.end_date.empty()) {
    return true;
  }
  return meta.start_date <= excl.end_date && meta.end_date >= excl.start_date;
}

} // namespace

TEST_F(FaissIndexBackendTest, SelfMatchExclusionExactOverlapAndNonOverlap) {
  const int w = 5;
  const std::vector<float> target_shape = {10.0f, 30.0f, 15.0f, 45.0f, 20.0f};

  FaissIndexBackend backend;

  // 1. Earlier non-overlapping window on RELIANCE.NS (2024-01-01..2024-01-05)
  backend.build_index({target_shape}, make_sequential_dates(2024, 1, 1, 5), w,
                      "RELIANCE.NS");

  // 2. Contiguous 15-bar RELIANCE.NS block (2024-02-01..2024-02-15) containing:
  //    - 2024-02-01..2024-02-05 (non-overlapping before exclude)
  //    - 2024-02-02..2024-02-06 (1-day left boundary overlap)
  //    - 2024-02-03..2024-02-07 .. 2024-02-09..2024-02-13 (partial/exact overlaps)
  //    - 2024-02-06..2024-02-10 (exact match)
  //    - 2024-02-10..2024-02-14 (1-day right boundary overlap)
  //    - 2024-02-11..2024-02-15 (non-overlapping after exclude)
  std::vector<float> feb_prices = {50.0f, 52.0f, 48.0f, 55.0f, 49.0f,
                                   10.0f, 30.0f, 15.0f, 45.0f, 20.0f,
                                   42.0f, 48.0f, 40.0f, 51.0f, 44.0f};
  backend.build_index({feb_prices}, make_sequential_dates(2024, 2, 1, 15), w,
                      "RELIANCE.NS");

  // 3. Different instrument TCS.NS on exact same dates (2024-02-06..2024-02-10)
  backend.build_index({target_shape}, make_sequential_dates(2024, 2, 6, 5), w,
                      "TCS.NS");

  // Total vectors: 1 + 11 + 1 = 13
  ASSERT_EQ(backend.get_total_vectors(), 13u);

  // Backward compatibility: 3-arg search returns all matches including exact self-match
  auto unfiltered = backend.search({target_shape}, 13, w);
  ASSERT_EQ(unfiltered.size(), 13u);
  bool found_self = false;
  for (const auto &r : unfiltered) {
    if (r.metadata.instrument == "RELIANCE.NS" &&
        r.metadata.start_date == "2024-02-06" &&
        r.metadata.end_date == "2024-02-10") {
      found_self = true;
    }
  }
  EXPECT_TRUE(found_self);

  // 4-arg search with QueryExclusion on [2024-02-06, 2024-02-10]
  QueryExclusion excl{"RELIANCE.NS", "2024-02-06", "2024-02-10"};
  auto filtered = backend.search({target_shape}, 13, w, excl);

  // 9 overlapping windows on RELIANCE.NS (02-02..02-06 through 02-10..02-14) excluded;
  // 4 windows remain: RELIANCE 01-01..01-05, RELIANCE 02-01..02-05, RELIANCE 02-11..02-15, TCS 02-06..02-10.
  ASSERT_EQ(filtered.size(), 4u);

  bool saw_jan_reliance = false;
  bool saw_feb_before = false;
  bool saw_feb_after = false;
  bool saw_tcs_same_dates = false;

  for (const auto &r : filtered) {
    if (r.metadata.instrument == "RELIANCE.NS") {
      EXPECT_FALSE(windows_overlap(r.metadata, excl))
          << "Unexpected overlapping window: " << r.metadata.start_date << ".."
          << r.metadata.end_date;
      if (r.metadata.start_date == "2024-01-01" &&
          r.metadata.end_date == "2024-01-05") {
        saw_jan_reliance = true;
      } else if (r.metadata.start_date == "2024-02-01" &&
                 r.metadata.end_date == "2024-02-05") {
        saw_feb_before = true;
      } else if (r.metadata.start_date == "2024-02-11" &&
                 r.metadata.end_date == "2024-02-15") {
        saw_feb_after = true;
      }
    } else if (r.metadata.instrument == "TCS.NS" &&
               r.metadata.start_date == "2024-02-06" &&
               r.metadata.end_date == "2024-02-10") {
      saw_tcs_same_dates = true;
    }
  }

  EXPECT_TRUE(saw_jan_reliance);
  EXPECT_TRUE(saw_feb_before);
  EXPECT_TRUE(saw_feb_after);
  EXPECT_TRUE(saw_tcs_same_dates);
}

TEST_F(FaissIndexBackendTest, ExclusionCaseInsensitiveTrimmedAndEmptyDates) {
  const int w = 5;
  const std::vector<float> q = {10.0f, 30.0f, 15.0f, 45.0f, 20.0f};

  FaissIndexBackend backend;
  backend.build_index({q}, make_sequential_dates(2024, 1, 1, 5), w,
                      "RELIANCE.NS");
  backend.build_index({q}, make_sequential_dates(2024, 3, 1, 5), w,
                      "RELIANCE.NS");
  backend.build_index({q}, make_sequential_dates(2024, 3, 1, 5), w, "INFY.NS");
  ASSERT_EQ(backend.get_total_vectors(), 3u);

  // Case-insensitive + whitespace-trimmed instrument match
  QueryExclusion trimmed_ci{"  reliance.ns \t", "2024-03-01", "2024-03-05"};
  auto res_ci = backend.search({q}, 3, w, trimmed_ci);
  ASSERT_EQ(res_ci.size(), 2u);
  for (const auto &r : res_ci) {
    EXPECT_FALSE(r.metadata.instrument == "RELIANCE.NS" &&
                 r.metadata.start_date == "2024-03-01");
  }

  // Empty start_date & end_date with non-empty instrument excludes ALL windows of that instrument
  QueryExclusion all_reliance{"  RELIANCE.NS ", "", ""};
  auto res_all = backend.search({q}, 3, w, all_reliance);
  ASSERT_EQ(res_all.size(), 1u);
  EXPECT_EQ(res_all[0].metadata.instrument, "INFY.NS");

  // Empty/whitespace-only exclusion instrument behaves like 3-arg search
  QueryExclusion empty_excl{"   ", "2024-03-01", "2024-03-05"};
  auto res_none = backend.search({q}, 3, w, empty_excl);
  EXPECT_EQ(res_none.size(), 3u);
}

TEST_F(FaissIndexBackendTest, AdaptiveOverFetchReturnsFullKPastExcludedTopNeighbors) {
  const int w = 4;
  const int k = 3;
  const std::vector<float> linear_query = {1.0f, 2.0f, 3.0f, 4.0f};

  FaissIndexBackend backend;

  // 50-bar linear ramp on RELIANCE.NS -> 47 windows, ALL Z-score identical (distance ≈ 0)
  std::vector<float> ramp(50);
  for (int i = 0; i < 50; ++i) {
    ramp[i] = 10.0f + static_cast<float>(i);
  }
  backend.build_index({ramp}, make_sequential_dates(2024, 1, 1, 50), w,
                      "RELIANCE.NS");

  // 3 non-overlapping windows with slightly curved shape (distance > 0, ranked AFTER the 47 ramp windows).
  // Total vectors = 50 > initial fetch_k (3 + 2*4 + 32 = 43), forcing fetch_k doubling.
  std::vector<float> earlier_rel = {1.0f, 2.2f, 2.8f, 4.0f, 5.3f}; // 2 windows
  backend.build_index({earlier_rel}, make_sequential_dates(2023, 12, 1, 5), w,
                      "RELIANCE.NS");

  std::vector<float> tcs_win = {1.0f, 2.1f, 2.9f, 4.0f}; // 1 window
  backend.build_index({tcs_win}, make_sequential_dates(2024, 1, 10, 4), w,
                      "TCS.NS");

  ASSERT_EQ(backend.get_total_vectors(), 50u);

  // Exclude the entire 2024-01-01..2024-02-19 RELIANCE.NS block (all 47 top-ranked windows)
  QueryExclusion excl{"RELIANCE.NS", "2024-01-01", "2024-02-19"};
  auto results = backend.search({linear_query}, k, w, excl);

  ASSERT_EQ(results.size(), 3u);
  for (size_t i = 0; i < results.size(); ++i) {
    if (results[i].metadata.instrument == "RELIANCE.NS") {
      EXPECT_LT(results[i].metadata.end_date, "2024-01-01");
    } else {
      EXPECT_EQ(results[i].metadata.instrument, "TCS.NS");
    }
    if (i > 0) {
      EXPECT_LE(results[i - 1].distance, results[i].distance);
    }
  }
}

TEST_F(FaissIndexBackendTest, AdaptiveOverFetchSmallWindowCluster) {
  const int w = 4;
  const int k = 3;
  const std::vector<float> linear_query = {1.0f, 2.0f, 3.0f, 4.0f};

  FaissIndexBackend backend;
  // 8-bar linear ramp -> 5 overlapping windows on RELIANCE.NS (distance ≈ 0)
  std::vector<float> ramp = {10, 11, 12, 13, 14, 15, 16, 17};
  backend.build_index({ramp}, make_sequential_dates(2024, 5, 1, 8), w,
                      "RELIANCE.NS");

  // 3 non-overlapping windows with slightly different shapes
  backend.build_index({{1.0f, 2.2f, 2.8f, 4.0f, 5.4f}},
                      make_sequential_dates(2024, 1, 1, 5), w, "RELIANCE.NS");
  backend.build_index({{1.0f, 2.1f, 2.9f, 4.0f}},
                      make_sequential_dates(2024, 5, 1, 4), w, "HDFCBANK.NS");

  ASSERT_EQ(backend.get_total_vectors(), 8u);

  QueryExclusion excl{"RELIANCE.NS", "2024-05-03", "2024-05-06"};
  auto results = backend.search({linear_query}, k, w, excl);
  ASSERT_EQ(results.size(), 3u);
  for (const auto &r : results) {
    EXPECT_FALSE(r.metadata.instrument == "RELIANCE.NS" &&
                 windows_overlap(r.metadata, excl));
  }
}

TEST_F(FaissIndexBackendTest, AllowedInstrumentsFilterAndSelfMatchCombined) {
  const int w = 4;
  const std::vector<float> q = {10.0f, 30.0f, 15.0f, 45.0f};

  FaissIndexBackend backend;
  backend.build_index({q}, make_sequential_dates(2024, 1, 1, 4), w, "MARUTI.NS");
  backend.build_index({q}, make_sequential_dates(2024, 5, 1, 4), w, "MARUTI.NS");
  backend.build_index({q}, make_sequential_dates(2024, 5, 1, 4), w, "M&M.NS");
  backend.build_index({q}, make_sequential_dates(2024, 5, 1, 4), w, "INFY.NS");
  ASSERT_EQ(backend.get_total_vectors(), 4u);

  // Same-sector filter (Auto: MARUTI.NS + M&M.NS) + exclude current MARUTI window
  QueryFilter sector_filter;
  sector_filter.exclude = {"MARUTI.NS", "2024-05-01", "2024-05-04"};
  sector_filter.allowed_instruments = {" maruti.ns ", "M&M.NS"};

  auto sector_res = backend.search({q}, 5, w, sector_filter);
  ASSERT_EQ(sector_res.size(), 2u);
  for (const auto &r : sector_res) {
    EXPECT_TRUE(r.metadata.instrument == "MARUTI.NS" ||
                r.metadata.instrument == "M&M.NS");
    EXPECT_FALSE(r.metadata.instrument == "MARUTI.NS" &&
                 r.metadata.start_date == "2024-05-01");
  }

  // Same-stock filter (MARUTI.NS only) + exclude current window -> only Jan window remains
  QueryFilter same_stock_filter;
  same_stock_filter.exclude = {"MARUTI.NS", "2024-05-01", "2024-05-04"};
  same_stock_filter.allowed_instruments = {"MARUTI.NS"};

  auto stock_res = backend.search({q}, 5, w, same_stock_filter);
  ASSERT_EQ(stock_res.size(), 1u);
  EXPECT_EQ(stock_res[0].metadata.instrument, "MARUTI.NS");
  EXPECT_EQ(stock_res[0].metadata.start_date, "2024-01-01");

  // Unknown instrument allowlist -> returns 0 matches cleanly
  QueryFilter missing_filter;
  missing_filter.allowed_instruments = {"AAPL"};
  auto missing_res = backend.search({q}, 5, w, missing_filter);
  EXPECT_TRUE(missing_res.empty());
}

