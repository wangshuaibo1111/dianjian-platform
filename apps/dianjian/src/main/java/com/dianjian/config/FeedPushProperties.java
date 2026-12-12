package com.dianjian.config;

import lombok.Data;
import org.springframework.boot.context.properties.ConfigurationProperties;
import org.springframework.stereotype.Component;

/**
 * Feed 异步扇出配置。
 */
@Data
@Component
@ConfigurationProperties(prefix = "dianjian.feed.push")
public class FeedPushProperties {

    private boolean asyncEnabled = true;

    private int corePoolSize = 2;

    private int maxPoolSize = 4;

    private int queueCapacity = 1000;

    private int awaitTerminationSeconds = 10;
}
