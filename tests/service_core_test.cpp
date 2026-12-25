#include "service_core.h"
#include "c_api.h"
#include "csv_parser.h" // For RowMetadata
#include <atomic>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <gtest/gtest.h>
#include <string>
#include <thread>
#include <vector>

TEST(ServiceCoreTest, ConcurrentReads) {
    FinSearchService service;
    
    std::vector<std::vector<float>> feature_series = {
        {1.0f, 2.0f, 3.0f, 4.0f, 5.0f, 6.0f}
    };
    std::vector<RowMetadata> metadata = {
        {"Day1"}, {"Day2"}, {"Day3"}, {"Day4"}, {"Day5"}, {"Day6"}
    };
    int window_size = 3;
    
    service.build_index(feature_series, metadata, window_size, "^NSEI");
    EXPECT_EQ(service.get_total_vectors(), 4);
    
    std::atomic<int> success_count{0};

    auto worker = [&]() {
        std::vector<std::vector<float>> query = { {1.0f, 2.0f, 3.0f} };
        auto results = service.search(query, 2, window_size);
        if (results.size() == 2 && results[0].metadata.instrument == "^NSEI") {
            success_count++;
        }
    };
    
    std::vector<std::thread> threads;
    for (int i = 0; i < 20; ++i) {
        threads.emplace_back(worker);
    }
    
    for (auto &t : threads) {
        t.join();
    }

    EXPECT_EQ(success_count.load(), 20);
}

TEST(CApiTest, BuildAndSearchIncludesInstrumentWithoutDuplicateRow) {
    const std::string csv_path = "test_c_api_series.csv";
    const float closes[10] = {100.0f, 100.0f, 100.0f, 100.0f, 100.0f, 100.0f, 100.0f, 130.0f, 90.0f, 150.0f};
    {
        std::ofstream f(csv_path);
        f << "Date,Open,High,Low,Close,Volume\n";
        for (int i = 0; i < 10; ++i) {
            f << "2024-01-" << (i < 9 ? "0" : "") << (i + 1)
              << ",100,105,95," << closes[i] << ",1000\n";
        }
    }

    FinSearchServiceHandle handle = fin_search_service_create();
    ASSERT_NE(handle, nullptr);

    // Invalid instruments fail with -1
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), "", 4), -1);
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), "   ", 4), -1);
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), "BAD,SYM", 4), -1);
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), "BAD\nSYM", 4), -1);
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), nullptr, 4), -1);

    // Valid build with 10 rows and window_size=4 -> 7 windows (no duplicated 11th row)
    EXPECT_EQ(fin_search_service_build_index_from_csv(handle, csv_path.c_str(), "^NSEI", 4), 0);

    float close_q[4] = {100.0f, 130.0f, 90.0f, 150.0f};
    float vol_q[4] = {1000.0f, 1000.0f, 1000.0f, 1000.0f};
    const float* query_ptrs[2] = {close_q, vol_q};
    size_t out_count = 0;

    CSearchResult* results = fin_search_service_search(handle, query_ptrs, 2, 4, 1, &out_count);
    ASSERT_NE(results, nullptr);
    ASSERT_EQ(out_count, 1u);
    EXPECT_STREQ(results[0].instrument, "^NSEI");
    EXPECT_STREQ(results[0].start_date, "2024-01-07");
    EXPECT_STREQ(results[0].end_date, "2024-01-10");

    fin_search_free_results(results, out_count);
    fin_search_service_destroy(handle);
    std::filesystem::remove(csv_path);
}

TEST(ServiceCoreTest, SearchWithQueryExclusionAndBackwardCompatibility) {
    FinSearchService service;
    const int w = 4;
    const std::vector<float> shape = {10.0f, 30.0f, 15.0f, 45.0f};

    // Earlier non-overlapping RELIANCE.NS window: 2024-01-01..2024-01-04
    service.build_index({shape},
                        {{"2024-01-01"}, {"2024-01-02"}, {"2024-01-03"}, {"2024-01-04"}},
                        w, "RELIANCE.NS");

    // Overlapping RELIANCE.NS block: 2024-02-01..2024-02-08
    // Target window at 2024-02-03..2024-02-06; boundary overlaps at 02-01..02-04? No, 02-01..02-04 overlaps 02-03..02-06.
    // Let's include 2024-02-01..2024-02-09 (6 windows) around 2024-02-03..2024-02-06:
    //   02-01..02-04 (overlaps), 02-02..02-05 (overlaps), 02-03..02-06 (exact),
    //   02-04..02-07 (overlaps), 02-05..02-08 (overlaps), 02-06..02-09 (1-day overlap at 02-06)
    std::vector<float> feb_rel = {50.0f, 52.0f, 10.0f, 30.0f, 15.0f, 45.0f, 42.0f, 48.0f, 40.0f};
    std::vector<RowMetadata> feb_meta = {
        {"2024-02-01"}, {"2024-02-02"}, {"2024-02-03"},
        {"2024-02-04"}, {"2024-02-05"}, {"2024-02-06"},
        {"2024-02-07"}, {"2024-02-08"}, {"2024-02-09"}
    };
    service.build_index({feb_rel}, feb_meta, w, "RELIANCE.NS");

    // Non-overlapping later RELIANCE.NS window: 2024-02-10..2024-02-13
    service.build_index({shape},
                        {{"2024-02-10"}, {"2024-02-11"}, {"2024-02-12"}, {"2024-02-13"}},
                        w, "RELIANCE.NS");

    // Overlapping dates on a DIFFERENT instrument: INFY.NS 2024-02-03..2024-02-06
    service.build_index({shape},
                        {{"2024-02-03"}, {"2024-02-04"}, {"2024-02-05"}, {"2024-02-06"}},
                        w, "INFY.NS");

    // 3-arg backward compatible search returns all 9 windows
    auto all_results = service.search({shape}, 9, w);
    ASSERT_EQ(all_results.size(), 9u);

    // 4-arg search with trimmed, case-insensitive instrument excludes 6 overlapping Feb windows
    QueryExclusion excl{"  reliance.ns ", "2024-02-03", "2024-02-06"};
    auto filtered = service.search({shape}, 9, w, excl);
    ASSERT_EQ(filtered.size(), 3u);
    for (const auto &r : filtered) {
        if (r.metadata.instrument == "RELIANCE.NS") {
            bool is_jan = (r.metadata.start_date == "2024-01-01" && r.metadata.end_date == "2024-01-04");
            bool is_late_feb = (r.metadata.start_date == "2024-02-10" && r.metadata.end_date == "2024-02-13");
            EXPECT_TRUE(is_jan || is_late_feb);
        } else {
            EXPECT_EQ(r.metadata.instrument, "INFY.NS");
            EXPECT_EQ(r.metadata.start_date, "2024-02-03");
        }
    }

    // Empty start_date & end_date excludes all RELIANCE.NS windows
    QueryExclusion excl_all{"RELIANCE.NS", "", ""};
    auto only_infy = service.search({shape}, 9, w, excl_all);
    ASSERT_EQ(only_infy.size(), 1u);
    EXPECT_EQ(only_infy[0].metadata.instrument, "INFY.NS");
}

TEST(ServiceCoreTest, ConcurrentReadsWithExclusion) {
    FinSearchService service;
    const int w = 4;
    std::vector<float> ramp = {1.0f, 2.0f, 3.0f, 4.0f, 5.0f, 6.0f};
    std::vector<RowMetadata> meta = {
        {"2024-01-01"}, {"2024-01-02"}, {"2024-01-03"},
        {"2024-01-04"}, {"2024-01-05"}, {"2024-01-06"}
    };
    service.build_index({ramp}, meta, w, "RELIANCE.NS");
    service.build_index({{1.0f, 2.0f, 3.0f, 4.0f}},
                        {{"2024-01-01"}, {"2024-01-02"}, {"2024-01-03"}, {"2024-01-04"}},
                        w, "TCS.NS");

    std::atomic<int> ok{0};
    std::vector<std::thread> threads;
    for (int i = 0; i < 16; ++i) {
        threads.emplace_back([&]() {
            QueryExclusion excl{"RELIANCE.NS", "", ""};
            auto res = service.search({{1.0f, 2.0f, 3.0f, 4.0f}}, 4, w, excl);
            if (res.size() == 1 && res[0].metadata.instrument == "TCS.NS") {
                ok++;
            }
        });
    }
    for (auto &t : threads) {
        t.join();
    }
    EXPECT_EQ(ok.load(), 16);
}

TEST(CApiTest, SearchExcludingFiltersSelfMatchesAndHandlesNullsSafely) {
    const std::string rel_csv = "test_c_api_rel.csv";
    const std::string infy_csv = "test_c_api_infy.csv";
    // 10 rows with distinct final 4-bar shape at days 07..10
    const float closes[10] = {100.0f, 100.0f, 100.0f, 100.0f, 100.0f,
                              100.0f, 100.0f, 130.0f, 90.0f,  150.0f};
    for (const auto &path : {rel_csv, infy_csv}) {
        std::ofstream f(path);
        f << "Date,Open,High,Low,Close,Volume\n";
        for (int i = 0; i < 10; ++i) {
            f << "2024-01-" << (i < 9 ? "0" : "") << (i + 1)
              << ",100,105,95," << closes[i] << ",1000\n";
        }
    }

    FinSearchServiceHandle handle = fin_search_service_create();
    ASSERT_NE(handle, nullptr);
    ASSERT_EQ(fin_search_service_build_index_from_csv(handle, rel_csv.c_str(), "RELIANCE.NS", 4), 0);
    ASSERT_EQ(fin_search_service_build_index_from_csv(handle, infy_csv.c_str(), "INFY.NS", 4), 0);

    float close_q[4] = {100.0f, 130.0f, 90.0f, 150.0f};
    float vol_q[4] = {1000.0f, 1000.0f, 1000.0f, 1000.0f};
    const float* query_ptrs[2] = {close_q, vol_q};

    // 1. Null / invalid inputs set *out_count = 0 safely
    size_t out_count = 99;
    EXPECT_EQ(fin_search_service_search_excluding(nullptr, query_ptrs, 2, 4, 2, "RELIANCE.NS", "2024-01-07", "2024-01-10", &out_count), nullptr);
    EXPECT_EQ(out_count, 0u);

    out_count = 99;
    EXPECT_EQ(fin_search_service_search_excluding(handle, nullptr, 2, 4, 2, "RELIANCE.NS", "2024-01-07", "2024-01-10", &out_count), nullptr);
    EXPECT_EQ(out_count, 0u);

    EXPECT_EQ(fin_search_service_search_excluding(handle, query_ptrs, 2, 4, 2, "RELIANCE.NS", "2024-01-07", "2024-01-10", nullptr), nullptr);

    // 2. NULL or "" exclude_instrument behaves identically to fin_search_service_search
    out_count = 0;
    CSearchResult* no_excl = fin_search_service_search_excluding(handle, query_ptrs, 2, 4, 2, nullptr, nullptr, nullptr, &out_count);
    ASSERT_NE(no_excl, nullptr);
    EXPECT_EQ(out_count, 2u);
    fin_search_free_results(no_excl, out_count);

    // 3. Exclude RELIANCE.NS [2024-01-07, 2024-01-10] -> keeps INFY.NS 01-07..01-10 and earlier non-overlapping RELIANCE.NS (<= 01-06)
    out_count = 0;
    CSearchResult* excl_win = fin_search_service_search_excluding(
        handle, query_ptrs, 2, 4, 14, " reliance.ns ", "2024-01-07", "2024-01-10", &out_count);
    ASSERT_NE(excl_win, nullptr);
    // 7 windows per instrument = 14 total; RELIANCE windows 01-04..01-07, 01-05..01-08, 01-06..01-09, 01-07..01-10 overlap -> 4 excluded, 10 remain
    EXPECT_EQ(out_count, 10u);
    for (size_t i = 0; i < out_count; ++i) {
        if (std::string(excl_win[i].instrument) == "RELIANCE.NS") {
            EXPECT_LT(std::string(excl_win[i].end_date), "2024-01-07");
        }
    }
    fin_search_free_results(excl_win, out_count);

    // 4. Non-empty exclude_instrument with NULL dates excludes all windows of RELIANCE.NS
    out_count = 0;
    CSearchResult* excl_inst = fin_search_service_search_excluding(
        handle, query_ptrs, 2, 4, 14, "RELIANCE.NS", nullptr, nullptr, &out_count);
    ASSERT_NE(excl_inst, nullptr);
    EXPECT_EQ(out_count, 7u);
    for (size_t i = 0; i < out_count; ++i) {
        EXPECT_STREQ(excl_inst[i].instrument, "INFY.NS");
    }
    fin_search_free_results(excl_inst, out_count);

    // 5. Filtered search restricting allowed_instruments to RELIANCE.NS while excluding 01-07..01-10
    const char* allowed[1] = {" reliance.ns "};
    out_count = 0;
    CSearchResult* filtered_rel = fin_search_service_search_filtered(
        handle, query_ptrs, 2, 4, 14, "RELIANCE.NS", "2024-01-07", "2024-01-10",
        allowed, 1, &out_count);
    ASSERT_NE(filtered_rel, nullptr);
    // 7 RELIANCE windows minus 4 overlapping = 3 non-overlapping RELIANCE windows
    EXPECT_EQ(out_count, 3u);
    for (size_t i = 0; i < out_count; ++i) {
        EXPECT_STREQ(filtered_rel[i].instrument, "RELIANCE.NS");
        EXPECT_LT(std::string(filtered_rel[i].end_date), "2024-01-07");
    }
    fin_search_free_results(filtered_rel, out_count);

    fin_search_service_destroy(handle);
    std::filesystem::remove(rel_csv);
    std::filesystem::remove(infy_csv);
}
